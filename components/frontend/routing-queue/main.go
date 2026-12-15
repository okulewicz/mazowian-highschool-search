package main

import (
	"context"
	"errors"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"time"
)

var errQueueFull = errors.New("routing queue full")

type gate struct {
	active  chan struct{}
	waiting chan struct{}
}

func newGate(active, waiting int) *gate {
	return &gate{active: make(chan struct{}, active), waiting: make(chan struct{}, waiting)}
}

func (g *gate) acquire(ctx context.Context) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	select {
	case g.waiting <- struct{}{}:
		defer func() { <-g.waiting }()
	default:
		return errQueueFull
	}
	select {
	case g.active <- struct{}{}:
		if err := ctx.Err(); err != nil {
			g.release()
			return err
		}
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func (g *gate) release() { <-g.active }

func handler(g *gate, upstream http.Handler) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	mux.HandleFunc("/otp/gtfs/v1", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			w.WriteHeader(http.StatusMethodNotAllowed)
			return
		}
		if err := g.acquire(r.Context()); err != nil {
			if errors.Is(err, errQueueFull) {
				http.Error(w, "Routing queue is full", http.StatusTooManyRequests)
			}
			return
		}
		defer g.release()
		upstream.ServeHTTP(w, r)
	})
	return mux
}

func newProxy(target *url.URL) *httputil.ReverseProxy {
	return &httputil.ReverseProxy{
		Rewrite: func(request *httputil.ProxyRequest) {
			request.SetURL(target)
			request.Out.Host = target.Host
		},
		Transport: &http.Transport{
			Proxy:                 nil,
			DialContext:           (&net.Dialer{Timeout: 3 * time.Second}).DialContext,
			ResponseHeaderTimeout: 1800 * time.Second,
			IdleConnTimeout:       90 * time.Second,
		},
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, _ error) {
			log.Print("Routing upstream unavailable")
			http.Error(w, "Routing unavailable", http.StatusBadGateway)
		},
	}
}

func main() {
	target := &url.URL{Scheme: "http", Host: "otp:8080"}
	proxy := newProxy(target)
	server := &http.Server{
		Addr:              "127.0.0.1:8081",
		Handler:           handler(newGate(10, 256), proxy),
		ReadHeaderTimeout: 5 * time.Second,
	}
	log.Fatal(server.ListenAndServe())
}
