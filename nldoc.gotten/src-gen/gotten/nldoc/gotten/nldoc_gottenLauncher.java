package gotten.nldoc.gotten;

import gotten.NldocProcessor.NldocProcessorNldocMR1.NldocProcessorNldocMR1;
import gotten.NldocProcessor.NldocProcessorNldocMR2.NldocProcessorNldocMR2;
import gotten.NldocProcessor.NldocProcessorNldocMR3.NldocProcessorNldocMR3;
import gotten.NldocProcessor.NldocProcessorNldocMR4.NldocProcessorNldocMR4;
import gotten.NldocProcessor.NldocProcessorNldocMR5.NldocProcessorNldocMR5;
import gotten.NldocProcessor.NldocProcessorNldocMR6.NldocProcessorNldocMR6;
import gotten.NldocProcessor.NldocProcessorNldocMR7.NldocProcessorNldocMR7;
import gotten.NldocProcessor.NldocProcessorNldocMR8.NldocProcessorNldocMR8;
import gotten.NldocProcessor.NldocProcessorNldocMR9.NldocProcessorNldocMR9;
import gotten.NldocProcessor.NldocProcessorNldocMR10.NldocProcessorNldocMR10;
import gotten.NldocProcessor.NldocProcessorNldocMR11.NldocProcessorNldocMR11;
import java.util.Map;
import java.util.TreeMap;
import java.util.AbstractMap.SimpleEntry;

public class nldoc_gottenLauncher {
	private Map<String, Map<String, Map<String, SimpleEntry<Boolean, Boolean>>>> results = new TreeMap<String, Map<String, Map<String, SimpleEntry<Boolean, Boolean>>>>();

	public Map<String, Map<String, Map<String, SimpleEntry<Boolean, Boolean>>>> evaluateNldocProcessor() {
		results.put("NldocProcessor#MR1", NldocProcessorNldocMR1.evaluateMR1());
		results.put("NldocProcessor#MR2", NldocProcessorNldocMR2.evaluateMR2());
		results.put("NldocProcessor#MR3", NldocProcessorNldocMR3.evaluateMR3());
		results.put("NldocProcessor#MR4", NldocProcessorNldocMR4.evaluateMR4());
		results.put("NldocProcessor#MR5", NldocProcessorNldocMR5.evaluateMR5());
		results.put("NldocProcessor#MR6", NldocProcessorNldocMR6.evaluateMR6());
		results.put("NldocProcessor#MR7", NldocProcessorNldocMR7.evaluateMR7());
		results.put("NldocProcessor#MR8", NldocProcessorNldocMR8.evaluateMR8());
		results.put("NldocProcessor#MR9", NldocProcessorNldocMR9.evaluateMR9());
		results.put("NldocProcessor#MR10", NldocProcessorNldocMR10.evaluateMR10());
		results.put("NldocProcessor#MR11", NldocProcessorNldocMR11.evaluateMR11());
		return results;
	}
}
