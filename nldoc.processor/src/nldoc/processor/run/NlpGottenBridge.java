package nldoc.processor.run;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;

/**
 * Python/spaCy extraction bridge; all MR comparisons reside in mrDSL.
 * No third-party Java libraries are needed. Java 21 compatible.
 *
 * Hook this class into the generated Gotten domain-processor/evaluator by
 * retrieving a map for each XMI input, and registering each value with the
 * corresponding output feature name. The Gotten-specific registration API
 * varies across generated environments and is intentionally not guessed here.
 */
public final class NlpGottenBridge {
    private static final String WIRE_HEADER = "NLP_GOTTEN_V3";
    private static final Set<String> FEATURE_NAMES = Set.of(
        "ComparedPosSource", "ComparedPosFollowup", "ComparedDepsSource", "ComparedDepsFollowup",
        "ComparedHeadsSource", "ComparedHeadsFollowup", "SourceEntitiesProjected", "FollowupEntitiesInTarget",
        "FollowupEntitiesProjected", "SourceEntitiesInOrigin", "AlignedCount", "UnalignedSource",
        "UnalignedFollowup", "HasPOS", "HasDependencies", "HasNER",
        "HasDocumentVectors", "SimilarityControl", "SimilarityContrast", "ProcessingTimeMs",
        "SourceOOVTokens", "FollowupOOVTokens", "SourceLemmaTokens", "FollowupLemmaTokens",
        "SourceNounChunkCount", "FollowupNounChunkCount", "SourceTokenCount", "FollowupTokenCount",
        "HasAlignedTokens"
    );

    private static final Map<String, String> EXPECTED_TYPES = Map.ofEntries(
        Map.entry("ComparedPosSource", "SET"),
        Map.entry("ComparedPosFollowup", "SET"),
        Map.entry("ComparedDepsSource", "SET"),
        Map.entry("ComparedDepsFollowup", "SET"),
        Map.entry("ComparedHeadsSource", "SET"),
        Map.entry("ComparedHeadsFollowup", "SET"),
        Map.entry("SourceEntitiesProjected", "SET"),
        Map.entry("FollowupEntitiesInTarget", "SET"),
        Map.entry("FollowupEntitiesProjected", "SET"),
        Map.entry("SourceEntitiesInOrigin", "SET"),
        Map.entry("AlignedCount", "INT"),
        Map.entry("UnalignedSource", "INT"),
        Map.entry("UnalignedFollowup", "INT"),
        Map.entry("HasPOS", "BOOL"),
        Map.entry("HasDependencies", "BOOL"),
        Map.entry("HasNER", "BOOL"),
        Map.entry("HasDocumentVectors", "BOOL"),
        Map.entry("SimilarityControl", "DOUBLE"),
        Map.entry("SimilarityContrast", "DOUBLE"),
        Map.entry("ProcessingTimeMs", "DOUBLE"),
        Map.entry("SourceOOVTokens", "SET"),
        Map.entry("FollowupOOVTokens", "SET"),
        Map.entry("SourceLemmaTokens", "SET"),
        Map.entry("FollowupLemmaTokens", "SET"),
        Map.entry("SourceNounChunkCount", "INT"),
        Map.entry("FollowupNounChunkCount", "INT"),
        Map.entry("SourceTokenCount", "INT"),
        Map.entry("FollowupTokenCount", "INT"),
        Map.entry("HasAlignedTokens", "BOOL")
    );

    private NlpGottenBridge() { }

    /** Read all runtime settings from nldoc.processor/data/config.txt. */
    public static Map<String, Object> evaluate(Path xmi, String spacyModel)
            throws IOException, InterruptedException {
        return evaluate(xmi, spacyModel, NldocConfig.load());
    }

    /** The processor may provide a previously loaded configuration for cache consistency. */
    static Map<String, Object> evaluate(Path xmi, String spacyModel, NldocConfig settings)
            throws IOException, InterruptedException {
        Path input = xmi.toAbsolutePath().normalize();
        if (!Files.isRegularFile(input)) {
            throw new IOException("No XMI file found: " + input);
        }
        String python = settings.pythonExecutable();
        Path adapterPath = settings.adapterPath();
        if (!Files.isRegularFile(adapterPath)) {
            throw new IOException("Python adapter not found: " + adapterPath
                    + " (edit adapter.path in " + settings.configFile() + ")");
        }
        long timeoutSeconds = settings.timeoutSeconds();

        List<String> command = new ArrayList<>();
        command.add(python);
        command.add(adapterPath.toString());
        command.add("--xmi");
        command.add(input.toString());
        command.add("--model");
        command.add(spacyModel);
        command.add("--wire");
        // The input is a live EMF Resource.save() snapshot. EInt zero-valued
        // start/end offsets can be omitted by EMF even if explicit on disk.
        // The adapter applies EInt defaults *only* in this bridge mode.
        command.add("--emf-serialized");
        if (settings.auditDirectory() != null) {
            Path auditPath = settings.auditDirectory();
            Files.createDirectories(auditPath);
            String safeModel = spacyModel.replaceAll("[^a-zA-Z0-9_-]", "_");
            command.add("--output");
            command.add(auditPath.resolve(input.getFileName() + "." + safeModel + ".json").toString());
        }
        Path stdout = Files.createTempFile("nldoc-gotten-out-", ".txt");
        Path stderr = Files.createTempFile("nldoc-gotten-err-", ".txt");
        try {
            ProcessBuilder pb = new ProcessBuilder(command);
            // The Python adapter reads the same data/config.txt itself. The
            // process inherits no Java property-based settings.
            pb.directory(settings.projectRoot().toFile());
            pb.redirectOutput(stdout.toFile());
            pb.redirectError(stderr.toFile());
            Process process = pb.start();
            boolean completed = process.waitFor(timeoutSeconds, TimeUnit.SECONDS);
            if (!completed) {
                process.destroyForcibly();
                process.waitFor();
                throw new IOException("spaCy processor timeout after " +
                    Duration.ofSeconds(timeoutSeconds) + ": " + input);
            }
            String outputText = Files.readString(stdout, StandardCharsets.UTF_8);
            String errorText = Files.readString(stderr, StandardCharsets.UTF_8);
            if (process.exitValue() != 0) {
                if (errorText.contains("No module named 'spacy'")) {
                    throw new IOException("spaCy is not installed in the Python interpreter "
                            + python + " configured in " + settings.configFile()
                            + ". Install dependencies into that exact interpreter with: "
                            + "<python.exe> -m pip install -r <nldoc.processor>/requirements.txt"
                            + ". Original error: " + errorText.strip());
                }
                throw new IOException("spaCy processor exited with " + process.exitValue() +
                    " for " + input + " using Python " + python + ": " + errorText);
            }
            return parseWire(outputText);
        } finally {
            Files.deleteIfExists(stdout);
            Files.deleteIfExists(stderr);
        }
    }

    /** Ensures collection output is a Set<String>, matching Gotten's Set type. */
    public static Map<String, Object> parseWire(String wireText) throws IOException {
        String[] lines = wireText.strip().split("\\R");
        if (lines.length == 0 || !WIRE_HEADER.equals(lines[0])) {
            throw new IOException("Invalid Gotten bridge wire header");
        }
        Map<String, Object> features = new LinkedHashMap<>();
        for (int i = 1; i < lines.length; i++) {
            String[] parts = lines[i].split("\\t", -1);
            if (parts.length != 3) throw new IOException("Malformed bridge line: " + lines[i]);
            String key = parts[0];
            if (!FEATURE_NAMES.contains(key) || features.containsKey(key)) {
                throw new IOException("Unexpected or repeated feature: " + key);
            }
            if (!EXPECTED_TYPES.get(key).equals(parts[1])) {
                throw new IOException("Invalid type for " + key + ": " + parts[1]);
            }
            final String decoded;
            try {
                decoded = new String(Base64.getDecoder().decode(parts[2]), StandardCharsets.UTF_8);
            } catch (IllegalArgumentException exc) {
                throw new IOException("Invalid base64 for feature " + key, exc);
            }
            Object value;
            try {
                value = switch (parts[1]) {
                    case "SET" -> decoded.isEmpty()
                            ? new LinkedHashSet<String>()
                            : new LinkedHashSet<>(Arrays.asList(decoded.split("\\u0000", -1)));
                    case "INT" -> Integer.valueOf(decoded);
                    case "DOUBLE" -> Double.valueOf(decoded);
                    case "STRING" -> decoded;
                    case "BOOL" -> {
                        if (!decoded.equals("true") && !decoded.equals("false")) {
                            throw new IllegalArgumentException("Invalid Boolean " + decoded);
                        }
                        yield Boolean.valueOf(decoded);
                    }
                    default -> throw new IOException("Unsupported wire type: " + parts[1]);
                };
            } catch (NumberFormatException exc) {
                throw new IOException("Non-numeric value for " + key, exc);
            }
            if (value instanceof Double d && !Double.isFinite(d)) {
                throw new IOException("Non-finite floating point value for " + key);
            }
            features.put(key, value);
        }
        if (!features.keySet().equals(FEATURE_NAMES)) {
            throw new IOException("Incomplete Gotten features; missing " +
                difference(FEATURE_NAMES, features.keySet()));
        }
        return Collections.unmodifiableMap(features);
    }

    private static Set<String> difference(Set<String> all, Set<String> contained) {
        Set<String> missing = new LinkedHashSet<>(all);
        missing.removeAll(contained);
        return missing;
    }

    /** Demonstration entry point; Gotten can call evaluate(...) directly. */
    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: NlpGottenBridge <corpus.xmi> <spaCy-model-name>");
            System.exit(64);
        }
        Map<String, Object> result = evaluate(Path.of(args[0]), args[1]);
        result.forEach((key, value) -> System.out.println(key + " = " + value));
    }
}
