package main

import (
	"testing"
	"time"
)

func TestLatency(t *testing.T) {
	var a, b latencyHistogram
	for i := 1; i <= 95; i++ {
		a.observe(time.Duration(i) * time.Microsecond)
	}
	for i := 0; i < 4; i++ {
		b.observe(1001 * time.Microsecond)
	}
	b.observe(5 * time.Second)
	a.merge(&b)
	for p, want := range map[int64]int64{50: 50, 95: 95, 99: 1010, 100: 5000000} {
		if got := a.percentile(100, p); got != want {
			t.Errorf("p%d = %d, want %d", p, got, want)
		}
	}
}
func TestEmptyAndCeiling(t *testing.T) {
	var h latencyHistogram
	if h.percentile(0, 95) != 0 {
		t.Fatal("empty histogram")
	}
	h.observe(time.Nanosecond)
	h.observe(1001 * time.Nanosecond)
	if h.percentile(2, 50) != 1 || h.percentile(2, 95) != 2 {
		t.Fatal("expected upper bounds")
	}
}
