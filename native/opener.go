package main

import "sync"

// opener shows the window: at once, or as soon as the server can be reached. Somebody who
// double-clicked while GeoDaCat was starting must not be left without an answer.
type opener struct {
	open func(url string)
	fail func()

	mu     sync.Mutex
	url    string
	wanted bool // somebody waits for the window
	broken bool // the server has failed several times in a row
}

// show is called when the user asks for the window.
func (o *opener) show() {
	o.mu.Lock()
	url, broken := o.url, o.broken
	o.wanted = url == "" && !broken
	o.mu.Unlock()
	if url != "" {
		o.open(url)
	} else if broken {
		o.fail()
	}
}

// changed is called with the address of the server, or "" while it is down.
func (o *opener) changed(url string) {
	o.mu.Lock()
	o.url = url
	open := url != "" && o.wanted
	if url != "" {
		o.wanted, o.broken = false, false
	}
	o.mu.Unlock()
	if open {
		o.open(url)
	}
}

// gaveUp is called when the server does not start, although it is tried again and again.
func (o *opener) gaveUp() {
	o.mu.Lock()
	tell := o.wanted
	o.wanted, o.broken = false, true
	o.mu.Unlock()
	if tell {
		o.fail()
	}
}
