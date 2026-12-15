package main

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestRequestsWaitForAvailableSlots(t *testing.T) {
	var active, peak atomic.Int32
	started := make(chan struct{}, 12)
	unblock := make(chan struct{})
	upstream := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		current := active.Add(1)
		for previous := peak.Load(); current > previous && !peak.CompareAndSwap(previous, current); previous = peak.Load() {
		}
		started <- struct{}{}
		<-unblock
		active.Add(-1)
		w.WriteHeader(http.StatusNoContent)
	})
	service := handler(newGate(10, 20), upstream)
	var workers sync.WaitGroup
	for i := 0; i < 12; i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			result := httptest.NewRecorder()
			service.ServeHTTP(result, httptest.NewRequest(http.MethodPost, "/otp/gtfs/v1", nil))
			if result.Code != http.StatusNoContent {
				t.Errorf("unexpected status: %d", result.Code)
			}
		}()
	}
	for i := 0; i < 10; i++ {
		select {
		case <-started:
		case <-time.After(5 * time.Second):
			t.Fatal("routing slots did not fill")
		}
	}
	select {
	case <-started:
		t.Fatal("more than ten requests reached the upstream")
	case <-time.After(100 * time.Millisecond):
	}
	close(unblock)
	workers.Wait()
	if peak.Load() != 10 {
		t.Fatalf("peak concurrency = %d, want 10", peak.Load())
	}
}

func TestProxyWaitsMoreThanOneMinuteForResponse(t *testing.T) {
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-time.After(61 * time.Second):
			w.WriteHeader(http.StatusNoContent)
		case <-r.Context().Done():
		}
	}))
	defer upstream.Close()
	target, err := url.Parse(upstream.URL)
	if err != nil {
		t.Fatal(err)
	}
	recorder := httptest.NewRecorder()
	ctx, cancel := context.WithTimeout(context.Background(), 70*time.Second)
	defer cancel()
	request := httptest.NewRequest(http.MethodPost, "/otp/gtfs/v1", nil).WithContext(ctx)
	newProxy(target).ServeHTTP(recorder, request)
	if recorder.Code != http.StatusNoContent {
		t.Fatalf("slow upstream returned status %d, want %d", recorder.Code, http.StatusNoContent)
	}
}

func TestQueueCapacityAndCancellation(t *testing.T) {
	g := newGate(1, 1)
	if err := g.acquire(context.Background()); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	result := make(chan error, 1)
	go func() { result <- g.acquire(ctx) }()
	deadline := time.Now().Add(5 * time.Second)
	for len(g.waiting) != 1 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if len(g.waiting) != 1 {
		t.Fatal("request did not enter the queue")
	}
	if err := g.acquire(context.Background()); !errors.Is(err, errQueueFull) {
		t.Fatalf("queue overflow returned %v", err)
	}
	cancel()
	if err := <-result; !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled request returned %v", err)
	}
	g.release()
	if err := g.acquire(context.Background()); err != nil {
		t.Fatal(err)
	}
	g.release()
}
