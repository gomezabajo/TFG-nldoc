package nldoc.processor.run;

import gotten.processor.run.Processor;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HexFormat;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

import org.eclipse.emf.ecore.EObject;
import org.eclipse.emf.ecore.resource.Resource;

/**
 * Gotten's concrete Processor implementation for the nldoc metamodel.
 *
 * Each resource contains precisely one nldoc:MetamorphicCase. Current Resource state
 * (including unsaved in-memory changes) is serialized before invoking spaCy.
 * The separate NlpGottenBridge invokes nlp_gotten_adapter.py and decodes
 * its 29 strictly typed output features.
 *
 * Configuration is loaded exclusively from nldoc.processor/data/config.txt,
 * relative to the nldoc.processor Eclipse project (not the Java working
 * directory). See README.md and the example configuration file.
 *
 * This class is deliberately discoverable by GottenUtils.getProcessors(),
 * which expects nldoc.processor.run.NldocProcessor in project nldoc.processor.
 */
public final class NldocProcessor extends Processor {
    private static final String ID = "NldocProcessor";
    private static final String METAMODEL = "nldoc.ecore";
    private static final String NS_URI = "http://www.example.org/nldoc";
    private static final Set<String> FEATURES = Set.of(
        "ComparedPosSource", "ComparedPosFollowup", "ComparedDepsSource", "ComparedDepsFollowup",
        "ComparedHeadsSource", "ComparedHeadsFollowup", "SourceEntitiesProjected", "FollowupEntitiesInTarget",
        "FollowupEntitiesProjected", "SourceEntitiesInOrigin", "AlignedCount", "UnalignedSource",
        "UnalignedFollowup", "HasPOS", "HasDependencies", "HasNER",
        "HasDocumentVectors", "SimilarityControl", "SimilarityContrast", "ProcessingTimeMs",
        "SourceOOVTokens", "FollowupOOVTokens", "SourceLemmaTokens", "FollowupLemmaTokens",
        "SourceNounChunkCount", "FollowupNounChunkCount", "SourceTokenCount", "FollowupTokenCount",
        "HasAlignedTokens"
    );

    /** Resource identity matters: two XMI resources may share the same URI. */
    private final Map<Resource, CachedResult> results =
            Collections.synchronizedMap(new IdentityHashMap<>());

    private record CachedResult(String digest, NldocConfig configuration,
                                Map<String, Object> features) { }

    public NldocProcessor() { }

    @Override
    public String getID() {
        return ID;
    }

    @Override
    public String getMetamodel() {
        return METAMODEL;
    }

    /**
     * Gotten convention: one value per Resource, followed by this Processor ID.
     * For a Set feature each value is a Set<String>, never a List<String>.
     * For an integer / floating point / Boolean feature each value is a boxed
     * Integer / Double / Boolean. Evaluation is lazy if execute() was not run.
     */
    @Override
    public Object getProcessorFeature(List<Resource> models, String name) {
        Objects.requireNonNull(models, "models");
        if (!FEATURES.contains(name)) {
            throw new IllegalArgumentException("Unknown nldoc output feature: " + name);
        }
        List<Object> values = new ArrayList<>(models.size() + 1);
        for (Resource model : models) {
            values.add(getOrEvaluate(Objects.requireNonNull(model, "model")).get(name));
        }
        if (!models.isEmpty()) {
            values.add(getID());
        }
        return values;
    }

    /**
     * nldoc has no separate model-to-program compilation: the native XMI is
     * directly understood by the Python adapter. Returns a model URI for the
     * optional Gotten generate hook. The actual, current content is always
     * snapshotted and evaluated inside execute()/getProcessorFeature().
     */
    @Override
    public String generate(String metamodel, Resource model) {
        Objects.requireNonNull(model, "model");
        requireCase(model);
        if (metamodel != null && !metamodel.isBlank()
                && !metamodel.endsWith(METAMODEL)) {
            throw new IllegalArgumentException("Unexpected metamodel: " + metamodel);
        }
        return model.getURI() == null ? "" : model.getURI().toString();
    }

    /**
     * Gotten's optional test-creation hook: copies an existing source XMI.
     * The tested follow-up transformations are supplied in complete EMF cases;
     * this processor does not invent or approve mutations.
     */
    @Override
    public String createTest(String pathInput, String pathOutput) {
        try {
            Path source = Path.of(Objects.requireNonNull(pathInput, "pathInput"))
                    .toAbsolutePath().normalize();
            Path target = Path.of(Objects.requireNonNull(pathOutput, "pathOutput"))
                    .toAbsolutePath().normalize();
            if (!Files.isRegularFile(source)) {
                throw new IOException("Missing source test: " + source);
            }
            if (source.equals(target)) return target.toString();
            if (target.getParent() != null) Files.createDirectories(target.getParent());
            Files.copy(source, target, StandardCopyOption.REPLACE_EXISTING);
            return target.toString();
        } catch (IOException ex) {
            throw new IllegalStateException("Cannot create nldoc test", ex);
        }
    }

    /**
     * Runs the NLP system under test over the current in-memory model state.
     * Returns 1 on success to follow the existing DfaProcessor convention.
     * Errors are propagated (never interpreted as a metamorphic violation).
     */
    @Override
    public int execute(List<Resource> models) {
        Objects.requireNonNull(models, "models");
        for (Resource model : models) {
            getOrEvaluate(Objects.requireNonNull(model, "model"));
        }
        return 1;
    }

    /** Convenience accessor useful for Java clients outside Gotten MR engine. */
    public Map<String, Object> evaluate(Resource model) {
        return getOrEvaluate(model);
    }

    /** Explicitly discard all retained outcomes (e.g. between study runs). */
    public void clearResults() {
        results.clear();
    }

    private Map<String, Object> getOrEvaluate(Resource model) {
        Objects.requireNonNull(model, "model");
        requireCase(model);
        final byte[] snapshot;
        try {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            // Use the *live* EMF resource, not its possibly stale disk URI.
            model.save(buffer, Collections.emptyMap());
            snapshot = buffer.toByteArray();
        } catch (IOException ex) {
            throw new IllegalStateException("Cannot serialize nldoc MetamorphicCase from "
                    + model.getURI(), ex);
        }
        String digest = sha256(snapshot);
        final NldocConfig configuration;
        try {
            configuration = NldocConfig.load();
        } catch (IOException ex) {
            throw new IllegalStateException("Cannot read nldoc.processor/data/config.txt: "
                    + ex.getMessage(), ex);
        }
        final String pipeline;
        try {
            pipeline = configuration.modelForLanguage(caseLanguage(model));
        } catch (IOException ex) {
            throw new IllegalStateException("Cannot select spaCy model for "
                    + model.getURI() + ": " + ex.getMessage(), ex);
        }
        CachedResult cached = results.get(model);
        if (cached != null && cached.digest().equals(digest)
                && cached.configuration().equals(configuration)) {
            return cached.features();
        }

        Path temporaryXmi = null;
        try {
            temporaryXmi = Files.createTempFile("nldoc-corpus-", ".xmi");
            Files.write(temporaryXmi, snapshot);
            Map<String, Object> features = NlpGottenBridge.evaluate(temporaryXmi, pipeline, configuration);
            if (!features.keySet().equals(FEATURES)) {
                throw new IllegalStateException("Unexpected output feature names: "
                        + features.keySet());
            }
            // The cache binds to the source Resource and its content digest.
            results.put(model, new CachedResult(digest, configuration, features));
            return features;
        } catch (IOException ex) {
            throw new IllegalStateException("spaCy execution failed for "
                    + model.getURI() + " using " + pipeline + ": " + ex.getMessage(), ex);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("spaCy execution interrupted for "
                    + model.getURI(), ex);
        } finally {
            if (temporaryXmi != null) {
                try {
                    Files.deleteIfExists(temporaryXmi);
                } catch (IOException ex) {
                    System.err.println("[NldocProcessor] Failed to delete temporary XMI: "
                            + temporaryXmi + ": " + ex.getMessage());
                }
            }
        }
    }

    /** Read the currently edited EMF case language (without using the file name). */
    private static String caseLanguage(Resource model) {
        EObject root = model.getContents().get(0);
        var languageFeature = root.eClass().getEStructuralFeature("language");
        if (languageFeature == null) {
            throw new IllegalArgumentException("MetamorphicCase lacks language feature: "
                    + model.getURI());
        }
        Object language = root.eGet(languageFeature);
        if (!(language instanceof String value) || value.isBlank()) {
            throw new IllegalArgumentException("MetamorphicCase language must be 'en' or 'es': "
                    + model.getURI());
        }
        return value.trim().toLowerCase(java.util.Locale.ROOT);
    }

    private static void requireCase(Resource model) {
        if (model.getContents().size() != 1) {
            throw new IllegalArgumentException("Expected exactly one nldoc:MetamorphicCase in "
                    + model.getURI());
        }
        EObject root = model.getContents().get(0);
        if (!"MetamorphicCase".equals(root.eClass().getName())
                || !NS_URI.equals(root.eClass().getEPackage().getNsURI())) {
            throw new IllegalArgumentException("Incompatible nldoc instance at "
                    + model.getURI() + ": root EClass is " + root.eClass().getName()
                    + ", but the current mrDSL processor requires nldoc:MetamorphicCase. "
                    + "A legacy nldoc:Corpus file cannot be used directly. "
                    + "Move it outside nldoc.gotten/model/mrcases, then use "
                    + "nldoc.gotten/tools/migrate_legacy_cases.py to generate an "
                    + "UNREVIEWED self-contained case for subsequent review.");
        }
    }

    private static String sha256(byte[] data) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(data));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 is unavailable", ex);
        }
    }
}
