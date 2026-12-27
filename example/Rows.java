import java.util.ArrayList;
import java.util.Locale;
import java.util.TreeMap;

/** Deterministic short-lived JVM workload with several batches of records. */
public class Rows {
    record Row(long id, int key, long value) {}

    static long aggregate(int rows) {
        var totals = new TreeMap<Integer, Long>();
        long seed = 1234567;
        for (int first=0; first<rows; first+=4096) {
            var batch = new ArrayList<Row>(4096);
            for (int i=first; i<Math.min(rows, first+4096); i++) {
                seed = (seed * 1664525L + 1013904223L) & 0xFFFFFFFFL;
                batch.add(new Row(i, (int) (seed >>> 20), seed % 10000));
            }
            for (Row row: batch) totals.merge(row.key(), row.value(), Long::sum);
        }
        long result = 0;
        for (var entry : totals.entrySet()) result += entry.getKey() * entry.getValue();
        return result;
    }

    public static void main(String[] args) {
        int n = Integer.parseInt(args[0]);
        System.out.printf(Locale.ROOT, "%d %d%n", n, aggregate(n));
    }
}
