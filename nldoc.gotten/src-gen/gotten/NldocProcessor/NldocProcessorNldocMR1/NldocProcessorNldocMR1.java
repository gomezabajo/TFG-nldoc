package gotten.NldocProcessor.NldocProcessorNldocMR1;

import gotten.utils.IGottenExecutor;
import java.util.Map;
import java.util.TreeMap;
import java.util.AbstractMap.SimpleEntry;

public class NldocProcessorNldocMR1 implements IGottenExecutor {
	private static void registerMetamorphicResult(Map<String, Map<String, SimpleEntry<Boolean, Boolean>>> results,
			String ruleName, String entryName, boolean leftHandSideEntryValue, boolean rightHandSideEntryValue) {
		Map<String, SimpleEntry<Boolean, Boolean>> entryMap = null;
		if (results.get(entryName) != null) {
			entryMap = results.get(entryName);
		} else {
			entryMap = new TreeMap<String, SimpleEntry<Boolean, Boolean>>();
		}
		entryMap.put(ruleName, new SimpleEntry<Boolean, Boolean>(leftHandSideEntryValue, rightHandSideEntryValue));
		results.put(entryName, entryMap);
	}

	public static Map<String, Map<String, SimpleEntry<Boolean, Boolean>>> evaluateMR1() {
		Map<String, Map<String, SimpleEntry<Boolean, Boolean>>> results = new TreeMap<String, Map<String, SimpleEntry<Boolean, Boolean>>>();
		registerMetamorphicResult(results, "MR1",
				"mrcases/en_mr1_espacios.model#mrcases/followups/en_mr1_espacios/mr1/en_mr1_espacios_followup.model",
				true, true);
		if (results.isEmpty()) {
			System.err.println(
					"[Gotten] No paired evaluations for metamorphic rule MR1 (generated LHS entries=1, RHS entries=1). Check model directories, follow-up generation and feature names.");
		}
		return results;
	}
}
