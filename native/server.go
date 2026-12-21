package main

import (
	"bufio"
	"encoding/json"
	"io"
	"log"
	"os"
	"os/exec"
	"sync"
	"syscall"
	"time"

	"golang.org/x/sys/windows"
)

const (
	stopPatience = 10 * time.Second
	stableAfter  = time.Minute
)

var restartDelays = []time.Duration{time.Second, 2 * time.Second, 5 * time.Second, 15 * time.Second, 30 * time.Second}

type readyMessage struct {
	Event   string `json:"event"`
	URL     string `json:"url"`
	Version string `json:"version"`
}

// supervisor keeps the server running until stop is called.
type supervisor struct {
	layout   layout
	onChange func(url string) // called with the address, or "" while the server is down

	mu       sync.Mutex
	url      string
	started  bool
	stopping chan struct{}
	finished chan struct{}
}

func newSupervisor(l layout) *supervisor {
	return &supervisor{layout: l, stopping: make(chan struct{}), finished: make(chan struct{})}
}

func (s *supervisor) start(onChange func(url string)) {
	s.mu.Lock()
	defer s.mu.Unlock()
	select {
	case <-s.stopping:
		return // asked to quit before we got here
	default:
	}
	s.onChange, s.started = onChange, true
	go s.run()
}

func (s *supervisor) address() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.url
}

func (s *supervisor) setAddress(ready readyMessage) {
	s.mu.Lock()
	s.url = ready.URL
	s.mu.Unlock()
	if ready.URL == "" {
		os.Remove(s.layout.stateFile())
	} else if state, err := json.Marshal(ready); err == nil {
		if err := os.WriteFile(s.layout.stateFile(), state, 0o644); err != nil {
			log.Printf("could not write the state file: %v", err)
		}
	}
	select {
	case <-s.stopping: // the tray icon is already gone
	default:
		s.onChange(ready.URL)
	}
}

func (s *supervisor) run() {
	defer close(s.finished)
	for failures := 0; ; failures++ {
		started := time.Now()
		err := s.runOnce()
		s.setAddress(readyMessage{})
		if time.Since(started) > stableAfter {
			failures = 0
		}
		select {
		case <-s.stopping:
			return
		default:
		}
		delay := restartDelays[min(failures, len(restartDelays)-1)]
		log.Printf("the server stopped (%v), starting again in %s", err, delay)
		select {
		case <-s.stopping:
			return
		case <-time.After(delay):
		}
	}
}

func (s *supervisor) runOnce() error {
	cmd := exec.Command(s.layout.python(), "-m", "geodacat", "serve", "--exit-with-parent", "--data-dir", s.layout.data)
	// The installer test runs beside the installed catalogue, even when its port is free.
	if os.Getenv("GEODACAT_INSTALLER_TEST") == "1" && os.Getenv("GEODACAT_DATA_DIR") != "" {
		cmd.Args = append(cmd.Args, "--port", "18747")
	}
	cmd.Dir = s.layout.data
	cmd.Env = s.layout.environment(os.Environ())
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NO_WINDOW}
	cmd.Stderr = log.Writer()
	// The server stops by itself when this pipe closes, also if we crash.
	input, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	output, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		return err
	}
	if err := endWithUs(cmd.Process); err != nil {
		log.Printf("could not tie the server to this process: %v", err)
	}

	exited := make(chan struct{})
	go func() {
		select {
		case <-exited:
			return
		case <-s.stopping:
		}
		input.Close()
		select {
		case <-exited:
		case <-time.After(stopPatience):
			log.Print("the server did not stop in time, ending it")
			cmd.Process.Kill()
		}
	}()

	s.followOutput(output)
	err = cmd.Wait()
	close(exited)
	return err
}

func (s *supervisor) followOutput(output io.Reader) {
	lines := bufio.NewScanner(output)
	for lines.Scan() {
		var message readyMessage
		if json.Unmarshal(lines.Bytes(), &message) == nil && message.Event == "ready" {
			log.Printf("server %s ready at %s", message.Version, message.URL)
			s.setAddress(message)
		}
	}
}

// stop ends the server and returns when it is gone, so that it can finish writing.
func (s *supervisor) stop() {
	s.mu.Lock()
	close(s.stopping)
	started := s.started
	s.mu.Unlock()
	if started {
		<-s.finished
	}
}
