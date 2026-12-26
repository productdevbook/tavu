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

func check(client *http.Client, url string, expected []byte) bool {
	resp, err := client.Get(url)
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, int64(len(expected)+1)))
	return err == nil && resp.StatusCode == 200 && bytes.Equal(body, expected)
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
	const concurrency = 16
	flag.Parse()
	if (*route != "products" && *route != "batch") || (*n > 0) == (*duration > 0) || *offset < 0 || (*latency && *n > 0) || *duration < 0 || *n < 0 {
		log.Fatal("invalid route or load parameters")
	}
	port, err := os.ReadFile(filepath.Join(os.Getenv("TAVU_RUN_DIR"), "port"))
	if err != nil {
		log.Fatal(err)
	}
	var urls [8]string
	var want [8][]byte
	for i := range urls {
		path, b := fixture(*route, i)
		urls[i] = "http://127.0.0.1:" + string(port) + path
		want[i] = b
	}
	client := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: concurrency, DisableCompression: true}, Timeout: 5 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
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
				if check(client, urls[i], want[i]) {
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
