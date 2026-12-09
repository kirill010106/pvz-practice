import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.*;
import java.util.Iterator;

public final class ScenarioClock extends Clock {
    private final Iterator<String> times;
    ScenarioClock(Iterator<String> times) { this.times = times; }
    public ZoneId getZone() { return ZoneOffset.UTC; }
    public Clock withZone(ZoneId zone) {
        if (zone.equals(getZone())) return this;
        throw new UnsupportedOperationException("Scenario clock uses UTC");
    }
    public Instant instant() { return Instant.parse(times.next() + "Z"); }

    public static void main(String[] args) throws IOException {
        var clock = new ScenarioClock(Files.readAllLines(Path.of(args[0])).iterator());
        var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var output = new PrintWriter(System.out, true, StandardCharsets.UTF_8);
        Main.run(input, output, clock);
        if (clock.times.hasNext()) throw new IllegalStateException("Unused clock readings");
    }
}
