package nldoc.processor.run;

import java.io.IOException;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * Plain UTF-8 data/config.txt configuration for the editable nldoc.processor
 * Eclipse project. No Java -D flags or NLP_* environment variables are read.
 * Paths in the file are relative to the project directory, not the JVM cwd.
 */
public record NldocConfig(
        Path projectRoot,
        Path configFile,
        String pythonExecutable,
        Path adapterPath,
        String spacyModel,
        String spacyModelEnglish,
        String spacyModelSpanish,
        Path auditDirectory,
        long timeoutSeconds) {

    private static final Set<String> KEYS = Set.of(
        "python.executable", "adapter.path",
        "spacy.model", "spacy.model.en", "spacy.model.es",
        "audit.directory", "timeout.seconds"
    );

    /** Find data/config.txt from the plug-in classpath or current workspace. */
    public static NldocConfig load() throws IOException {
        Path classLocation = null;
        try {
            var codeSource = NldocConfig.class.getProtectionDomain().getCodeSource();
            if (codeSource != null) {
                classLocation = Path.of(codeSource.getLocation().toURI());
            }
        } catch (URISyntaxException | IllegalArgumentException exception) {
            // Running from a restricted classloader: try the working directory.
        }
        Path found = searchParents(classLocation);
        if (found == null) {
            found = searchParents(Path.of("").toAbsolutePath());
        }
        if (found == null) {
            throw new IOException("Cannot locate nldoc.processor/data/config.txt "
                    + "from the plug-in location or working directory. "
                    + "Open the nldoc.processor project and create data/config.txt.");
        }
        return fromProject(found);
    }

    /** Use when a caller already knows the physical Eclipse project location. */
    public static NldocConfig fromProject(Path projectDirectory) throws IOException {
        Path root = projectDirectory.toAbsolutePath().normalize();
        Path file = root.resolve("data/config.txt");
        if (!Files.isRegularFile(file)) {
            throw new IOException("Missing nldoc configuration: " + file);
        }
        Map<String, String> values = new LinkedHashMap<>();
        int lineNumber = 0;
        for (String line : Files.readAllLines(file, StandardCharsets.UTF_8)) {
            lineNumber++;
            String trimmed = line.trim();
            if (trimmed.isEmpty() || trimmed.startsWith("#") || trimmed.startsWith(";")) {
                continue;
            }
            int separator = line.indexOf('=');
            if (separator < 1) {
                throw new IOException(file + ":" + lineNumber
                        + ": expected key=value (one setting per line)");
            }
            String key = line.substring(0, separator).trim();
            String value = line.substring(separator + 1).trim();
            if (!KEYS.contains(key)) {
                throw new IOException(file + ":" + lineNumber + ": unknown setting '" + key + "'");
            }
            if (values.containsKey(key)) {
                throw new IOException(file + ":" + lineNumber + ": repeated setting '" + key + "'");
            }
            if (value.length() >= 2 && ((value.startsWith("\"") && value.endsWith("\""))
                    || (value.startsWith("'") && value.endsWith("'")))) {
                value = value.substring(1, value.length() - 1);
            }
            values.put(key, value);
        }
        for (String key : Set.of("python.executable", "adapter.path", "audit.directory", "timeout.seconds")) {
            if (!values.containsKey(key)) {
                throw new IOException(file + ": missing required setting '" + key + "'");
            }
        }
        for (String key : Set.of("python.executable", "adapter.path", "timeout.seconds")) {
            if (values.get(key).isBlank()) {
                throw new IOException(file + ": setting '" + key + "' must not be empty");
            }
        }
        final long timeout;
        try {
            timeout = Long.parseLong(values.get("timeout.seconds"));
        } catch (NumberFormatException exception) {
            throw new IOException(file + ": timeout.seconds must be a positive integer", exception);
        }
        if (timeout < 1) {
            throw new IOException(file + ": timeout.seconds must be positive");
        }
        if (blank(values.get("spacy.model.en")) && blank(values.get("spacy.model.es"))
                && blank(values.get("spacy.model"))) {
            throw new IOException(file + ": provide spacy.model.es and spacy.model.en "
                    + "(or legacy spacy.model for one-language projects)");
        }
        String python = values.get("python.executable");
        // A bare command ('python', 'python3', 'python.exe') is looked up on PATH.
        // A path with separators is resolved against the plug-in project root.
        if (python.contains("/") || python.contains("\\")) {
            python = projectPath(root, python).toString();
        }
        Path audit = values.get("audit.directory").isBlank()
                ? null : projectPath(root, values.get("audit.directory"));
        return new NldocConfig(root, file, python,
                projectPath(root, values.get("adapter.path")),
                values.get("spacy.model"), values.get("spacy.model.en"),
                values.get("spacy.model.es"), audit, timeout);
    }

    /** Language-specific spaCy pipeline selection from data/config.txt. */
    public String modelForLanguage(String language) throws IOException {
        String value = switch (language) {
            case "en" -> blank(spacyModelEnglish) ? spacyModel : spacyModelEnglish;
            case "es" -> blank(spacyModelSpanish) ? spacyModel : spacyModelSpanish;
            default -> throw new IOException("Unsupported nldoc case language: " + language
                    + "; only 'en' and 'es' are supported");
        };
        if (blank(value)) {
            throw new IOException("Missing spacy.model." + language + " in " + configFile
                    + " for a " + language + "-language MetamorphicCase");
        }
        final boolean matches = switch (language) {
            case "en" -> value.matches("en_core_web_(sm|md|lg|trf)");
            case "es" -> value.matches("es_core_news_(sm|md|lg)|es_dep_news_trf");
            default -> false;
        };
        if (!matches) {
            throw new IOException("Configured spaCy model '" + value + "' is not compatible "
                    + "with case language '" + language + "'. Set spacy.model." + language
                    + " in " + configFile + " to a supported model for that language.");
        }
        return value;
    }

    private static boolean blank(String value) {
        return value == null || value.isBlank();
    }

    private static Path projectPath(Path root, String value) {
        Path path = Path.of(value);
        return (path.isAbsolute() ? path : root.resolve(path)).toAbsolutePath().normalize();
    }

    private static Path searchParents(Path start) {
        if (start == null) return null;
        Path current = start.toAbsolutePath().normalize();
        if (!Files.isDirectory(current)) current = current.getParent();
        for (; current != null; current = current.getParent()) {
            if (Files.isRegularFile(current.resolve("data/config.txt"))
                    && "nldoc.processor".equals(current.getFileName().toString())) {
                return current;
            }
            Path child = current.resolve("nldoc.processor/data/config.txt");
            if (Files.isRegularFile(child)) return current.resolve("nldoc.processor");
        }
        return null;
    }
}
