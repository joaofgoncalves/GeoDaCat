package main

import (
	"os/exec"
	"testing"
	"time"
)

func TestAWindowThatDoesNotOpenIsBorrowed(t *testing.T) {
	borrowed := make(chan string, 1)
	p := &pane{otherwise: func(url string) { borrowed <- url }}
	p.start(exec.Command("cmd", "/c", "exit 3"), "http://127.0.0.1:1")
	select {
	case url := <-borrowed:
		if url != "http://127.0.0.1:1" {
			t.Errorf("opened %s", url)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("the user is left without a window")
	}
}

func TestClosingAWindowOpensNoOther(t *testing.T) {
	p := &pane{otherwise: func(url string) { t.Errorf("%s was opened again", url) }}
	p.start(exec.Command("cmd", "/c", "exit 0"), "http://127.0.0.1:1")
	for range 100 {
		p.mu.Lock()
		left := len(p.running)
		p.mu.Unlock()
		if left == 0 {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("the process is still counted")
}

func TestNothingOpensOnTheWayOut(t *testing.T) {
	p := &pane{otherwise: func(string) { t.Error("a window was opened") }}
	p.close()
	p.start(exec.Command("cmd", "/c", "exit 3"), "http://127.0.0.1:1")
	if len(p.running) != 0 {
		t.Error("a process was started")
	}
}
