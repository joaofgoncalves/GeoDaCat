package main

import (
	_ "embed"
	"flag"
	"os"

	"fyne.io/systray"

	"geodacat/native/internal/window"
)

//go:embed winres/icon.ico
var icon []byte

func specialFlags() func(layout) bool {
	show := flag.String("window", "", "show the interface at this address, in a process of its own")
	return func(l layout) bool {
		if *show != "" {
			os.Exit(showWindow(l, *show))
		}
		return false
	}
}

func letComeForward() { window.LetComeForward() }

func whereLogs(layout) string {
	return "The log files say why: right-click its icon in the taskbar tray and choose Show log files."
}

// announce has nothing to do: the icon says it.
func announce(string) {}

func leave() { systray.Quit() }

// systray does not wait for its own exit function, so the rest is stopped after it.
func untilLeft(ready func()) { systray.Run(ready, nil) }
