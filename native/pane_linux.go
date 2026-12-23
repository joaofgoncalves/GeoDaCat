package main

import "geodacat/native/internal/desktop"

// pane shows the interface in the browser of the user, which is not ours to close.
type pane struct{}

func newPane(layout) *pane { return &pane{} }

func (*pane) open(url string) { desktop.OpenWindow(url) }

func (*pane) close() {}
