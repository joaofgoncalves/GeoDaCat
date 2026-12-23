package main

import (
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"time"

	"geodacat/native/internal/desktop"
	"geodacat/native/internal/window"
)

// noWindow is the answer of the process that shows the interface when it could not.
const noWindow = 3

// showWindow is what that process does.
func showWindow(l layout, url string) int {
	os.MkdirAll(l.logs(), 0o755)
	logToFile(filepath.Join(l.logs(), "window.log"))
	if err := window.Run(window.Options{URL: url, Folder: l.data, Name: l.id()}); err != nil {
		log.Printf("the window: %v", err)
		return noWindow
	}
	return 0
}

// pane shows the interface in a process of its own, so that its end is not that of the server.
type pane struct {
	layout    layout
	otherwise func(url string) // opens it in a borrowed window

	mu      sync.Mutex
	running map[*exec.Cmd]chan struct{}
	closing bool
}

func newPane(l layout) *pane { return &pane{layout: l, otherwise: desktop.OpenWindow} }

const (
	proven       = 30 * time.Second // a window that lived this long is worth a second try
	panePatience = 6 * time.Second
)

// open shows the window or brings it forward. The second process finds the first by itself.
func (p *pane) open(url string) {
	program, err := os.Executable()
	if err != nil {
		p.otherwise(url)
		return
	}
	cmd := exec.Command(program, "--window", url)
	cmd.Dir = p.layout.data
	p.start(cmd, url)
}

func (p *pane) start(cmd *exec.Cmd, url string) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.closing {
		return
	}
	window.LetComeForward()
	if err := cmd.Start(); err != nil {
		log.Printf("could not start the window: %v", err)
		p.otherwise(url)
		return
	}
	if err := endWithUs(cmd.Process, true); err != nil {
		log.Printf("could not tie the window to this process: %v", err)
	}
	if p.running == nil {
		p.running = map[*exec.Cmd]chan struct{}{}
	}
	ended := make(chan struct{})
	p.running[cmd] = ended
	go p.watch(cmd, url, ended, time.Now())
}

func (p *pane) watch(cmd *exec.Cmd, url string, ended chan struct{}, started time.Time) {
	err := cmd.Wait()
	close(ended)
	p.mu.Lock()
	delete(p.running, cmd)
	closing := p.closing
	p.mu.Unlock()
	if err == nil || closing {
		return
	}
	log.Printf("the window ended: %v", err)
	if time.Since(started) > proven {
		p.open(url)
	} else {
		p.otherwise(url)
	}
}

// close asks the window to close and waits for it. What it does not finish in time ends with us.
func (p *pane) close() {
	p.mu.Lock()
	p.closing = true
	left := make([]chan struct{}, 0, len(p.running))
	for _, ended := range p.running {
		left = append(left, ended)
	}
	p.mu.Unlock()
	if len(left) == 0 {
		return
	}
	window.Close(p.layout.id())
	deadline := time.After(panePatience)
	for _, ended := range left {
		select {
		case <-ended:
		case <-deadline:
			log.Print("the window did not close in time")
			return
		}
	}
}
