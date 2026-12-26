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

func main() {
	route := flag.String("route", "products", "products or batch")
	n := flag.Int64("n", 0, "fixed number of requests")
	duration := flag.Duration("duration", 0, "timed load duration")
	offset := flag.Int("offset", 0, "first fixture")
	const concurrency = 16
	flag.Parse()
	if (*route != "products" && *route != "batch") || (*n > 0) == (*duration > 0) || *offset < 0 {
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
	type counts struct{ OK, Errors int64 }
	done := make(chan counts, concurrency)
	start := time.Now()
	deadline := start.Add(*duration)
	for k := 0; k < concurrency; k++ {
		go func() {
			var c counts
			for *n > 0 || time.Now().Before(deadline) {
				j := seq.Add(1) - 1
				if *n > 0 && j >= *n {
					break
				}
				i := (int(j) + *offset) % len(urls)
				if check(client, urls[i], want[i]) {
					c.OK++
				} else {
					c.Errors++
				}
			}
			done <- c
		}()
	}
	var total counts
	for k := 0; k < concurrency; k++ {
		c := <-done
		total.OK += c.OK
		total.Errors += c.Errors
	}
	elapsed := time.Since(start).Seconds()
	if *n > 0 {
		if total.Errors != 0 || total.OK != *n {
			log.Fatalf("probe failed: %+v", total)
		}
		fmt.Println(*route, total.OK)
	} else {
		if err := json.NewEncoder(os.Stdout).Encode(map[string]any{"ok": total.OK, "errors": total.Errors, "seconds": elapsed}); err != nil {
			log.Fatal(err)
		}
	}
}
