package main

import (
	"net/http"
	"net/http/httptest"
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

func TestResponseContract(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "POST" || r.URL.RequestURI() != "/products/0" {
			w.WriteHeader(400)
			return
		}
		w.WriteHeader(404)
		w.Write([]byte("bad"))
	}))
	defer srv.Close()
	for _, tc := range []struct {
		method string
		status int
		body   string
		want   bool
	}{
		{"POST", 404, "bad", true}, {"GET", 404, "bad", false}, {"POST", 200, "bad", false},
		{"POST", 404, "ba", false}, {"POST", 404, "BAD", false}, {"POST", 404, "", false},
	} {
		if check(srv.Client(), tc.method, srv.URL+"/products/0", tc.status, []byte(tc.body)) != tc.want {
			t.Errorf("unexpected check result for %+v", tc)
		}
	}
}
