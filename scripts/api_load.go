// Fixed-count correctness probe for Tavu and independent timed HTTP/1.1 load test.
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"sync/atomic"
	"time"
)

type item struct {
	ID       int `json:"id"`
	Category int `json:"category"`
	Price    int `json:"price"`
}

func fixture(route string, i int) (string, []byte) {
	if route == "batch" {
		n := 1200 + i*10
		total := 0
		for j := 0; j < n; j++ {
			total += j * 19 % 23
		}
		return "/" + strconv.Itoa(n), []byte(strconv.Itoa(total))
	}
	var result struct {
		Items []item `json:"items"`
		Total int    `json:"total"`
	}
	for j := i; j < 256; j += 8 {
		price := (j*37 + 19) % 10000
		result.Items = append(result.Items, item{j, i, price})
		result.Total += price
	}
	b, err := json.Marshal(result)
	if err != nil {
		log.Fatal(err)
	}
	return "/products/" + strconv.Itoa(i), b
}

type boundary struct {
	method, path string
	status       int
	body         string
}

func boundaries(route string) []boundary {
	if route == "batch" {
		cases := []boundary{{"GET", "/1", 200, "0"}, {"GET", "/2", 200, "19"}}
		for _, path := range []string{"/0", "/20001", "/1.5", "/", "/-1", "/01", "/0x10", "//1", "/1?x=1"} {
			cases = append(cases, boundary{"GET", path, 400, ""})
		}
		return cases
	}
	cases := []boundary{{"POST", "/products/0", 404, ""}}
	for _, path := range []string{"/products/8", "/products/-1", "/products/x", "/products/", "/products/00", "/products/1?x=1", "/other/1"} {
		cases = append(cases, boundary{"GET", path, 404, ""})
	}
	return cases
}

func check(client *http.Client, method, url string, status int, expected []byte) bool {
	req, err := http.NewRequest(method, url, nil)
	if err != nil {
		return false
	}
	resp, err := client.Do(req)
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, int64(len(expected)+1)))
	return err == nil && resp.StatusCode == status && bytes.Equal(body, expected)
}

// Decimal buckets give exact microsecond ceilings through 1 ms and at most
// 1% rounding above that. Each worker records locally, without a shared lock.
type latencyHistogram struct {
	bins  [6][1001]int64
	maxUS int64
}

func (h *latencyHistogram) observe(elapsed time.Duration) {
	us := max(int64(1), (elapsed.Nanoseconds()+999)/1000)
	h.maxUS = max(h.maxUS, us)
	level := 0
	for us > 1000 && level < len(h.bins)-1 {
		us = (us + 9) / 10
		level++
	}
	h.bins[level][min(us, 1000)]++
}

func (h *latencyHistogram) merge(other *latencyHistogram) {
	h.maxUS = max(h.maxUS, other.maxUS)
	for i := range h.bins {
		for j, n := range other.bins[i] {
			h.bins[i][j] += n
		}
	}
}

func (h *latencyHistogram) percentile(count, p int64) int64 {
	if count == 0 {
		return 0
	}
	remaining := (count*p + 99) / 100
	scale := int64(1)
	for level := range h.bins {
		for i, n := range h.bins[level] {
			remaining -= n
			if remaining <= 0 {
				if level == len(h.bins)-1 && i == 1000 {
					return h.maxUS
				}
				return min(h.maxUS, int64(i)*scale)
			}
		}
		scale *= 10
	}
	panic("latency sample count mismatch")
}

func main() {
	route := flag.String("route", "products", "products or batch")
	n := flag.Int64("n", 0, "fixed number of requests")
	duration := flag.Duration("duration", 0, "timed load duration")
	latency := flag.Bool("latency", false, "measure successful timed requests including body verification")
	offset := flag.Int("offset", 0, "first fixture")
	var concurrency int
	flag.IntVar(&concurrency, "concurrency", 16, "HTTP workers (1 to 256)")
	verify := flag.Bool("boundaries", false, "check method, path, status and response body separately before fixed-count work")
	flag.Parse()
	if flag.NArg() != 0 || concurrency < 1 || concurrency > 256 || (*verify && *n <= 0) || (*route != "products" && *route != "batch") || (*n > 0) == (*duration > 0) || *offset < 0 || (*latency && *n > 0) || *duration < 0 || *n < 0 {
		log.Fatal("invalid route or load parameters")
	}
	port, err := os.ReadFile(filepath.Join(os.Getenv("TAVU_RUN_DIR"), "port"))
	if err != nil {
		log.Fatal(err)
	}
	portNumber, err := strconv.Atoi(string(port))
	if err != nil || portNumber < 1 || portNumber > 65535 {
		log.Fatal("invalid port")
	}
	base := "http://127.0.0.1:" + strconv.Itoa(portNumber)
	var urls [8]string
	var want [8][]byte
	for i := range urls {
		path, b := fixture(*route, i)
		urls[i] = base + path
		want[i] = b
	}
	client := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: concurrency, DisableCompression: true}, Timeout: 5 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	if *verify {
		for _, test := range boundaries(*route) {
			if !check(client, test.method, base+test.path, test.status, []byte(test.body)) {
				log.Fatalf("unexpected response for %s %s (expected %d and %q)", test.method, test.path, test.status, test.body)
			}
		}
		fmt.Println("boundaries", len(boundaries(*route)))
	}
	var seq atomic.Int64
	type counts struct {
		OK, Errors int64
		times      *latencyHistogram
	}
	done := make(chan counts, concurrency)
	start := time.Now()
	deadline := start.Add(*duration)
	for k := 0; k < concurrency; k++ {
		go func() {
			var c counts
			if *latency {
				c.times = new(latencyHistogram)
			}
			for *n > 0 || time.Now().Before(deadline) {
				j := seq.Add(1) - 1
				if *n > 0 && j >= *n {
					break
				}
				i := (int(j%8) + *offset%8) % len(urls)
				var before time.Time
				if *latency {
					before = time.Now()
				}
				if check(client, http.MethodGet, urls[i], http.StatusOK, want[i]) {
					c.OK++
					if *latency {
						c.times.observe(time.Since(before))
					}
				} else {
					c.Errors++
				}
			}
			done <- c
		}()
	}
	var total counts
	var histograms []*latencyHistogram
	for k := 0; k < concurrency; k++ {
		c := <-done
		total.OK += c.OK
		total.Errors += c.Errors
		if *latency {
			histograms = append(histograms, c.times)
		}
	}
	elapsed := time.Since(start).Seconds()
	if *n > 0 {
		if total.Errors != 0 || total.OK != *n {
			log.Fatalf("probe failed: %+v", total)
		}
		fmt.Println(*route, total.OK)
	} else {
		result := map[string]any{"ok": total.OK, "errors": total.Errors, "seconds": elapsed}
		if *latency {
			var h latencyHistogram
			for _, part := range histograms {
				h.merge(part)
			}
			result["latency_us"] = map[string]int64{"p50": h.percentile(total.OK, 50), "p95": h.percentile(total.OK, 95), "p99": h.percentile(total.OK, 99), "max": h.maxUS}
		}
		if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
			log.Fatal(err)
		}
	}
}
