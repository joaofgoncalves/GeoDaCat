package main

import (
	_ "embed"
	"flag"
	"log"
	"os"
	"path/filepath"
	"time"

	"fyne.io/systray"

	"geodacat/native/internal/desktop"
)

//go:embed winres/icon.ico
var icon []byte

func main() {
	background := flag.Bool("background", false, "start without opening a window")
	quit := flag.Bool("quit", false, "ask the running copy to quit, then wait for it")
	forget := flag.Bool("forget-passwords", false, "remove the passwords of databases that Windows keeps for this catalogue")
	flag.Parse()

	l, err := findLayout()
	if err != nil {
		fail(err, *quit)
	}
	// The installer runs this from a temporary folder, without the rest of the program.
	if *quit {
		if err := quitRunningCopy(l, 20*time.Second); err != nil {
			fail(err, true)
		}
		return
	}
	if *forget {
		if err := l.command("forget-passwords", "--data-dir", l.data).Run(); err != nil {
			fail(err, true)
		}
		return
	}
	if err := l.prepare(); err != nil {
		fail(err, false)
	}
	running, err := claimInstance(l)
	if err != nil {
		fail(err, false)
	}
	if running == nil {
		signal(l, "show")
		return
	}
	logToFile(filepath.Join(l.logs(), "launcher.log"))
	runTray(l, running, !*background)
}

func fail(err error, silent bool) {
	if !silent {
		desktop.ShowError("GeoDaCat could not start: " + err.Error())
	}
	os.Exit(1)
}

func logToFile(path string) {
	if info, err := os.Stat(path); err == nil && info.Size() > 1_000_000 {
		os.Rename(path, path+".old")
	}
	if file, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644); err == nil {
		log.SetOutput(file)
	}
}

func runTray(l layout, running *instance, openAtStart bool) {
	server := newSupervisor(l)
	ready := func() {
		systray.SetIcon(icon)
		systray.SetTooltip("GeoDaCat is starting")
		open := systray.AddMenuItem("Open GeoDaCat", "")
		systray.AddSeparator()
		logs := systray.AddMenuItem("Show log files", "")
		quit := systray.AddMenuItem("Quit", "")

		window := &opener{wanted: openAtStart, open: desktop.OpenWindow, fail: func() {
			// On its own, because the message waits for an answer.
			go desktop.ShowError("GeoDaCat cannot start. It keeps trying.\n\nThe log files say why: " +
				"right-click its icon in the taskbar tray and choose Show log files.")
		}}
		server.start(func(url string) {
			if url == "" {
				systray.SetTooltip("GeoDaCat is not running")
			} else {
				systray.SetTooltip("GeoDaCat is running")
			}
			window.changed(url)
		}, window.gaveUp)
		show := window.show
		systray.SetOnTapped(show)
		go running.listen(show, systray.Quit)
		go func() {
			for {
				select {
				case <-open.ClickedCh:
					show()
				case <-logs.ClickedCh:
					desktop.OpenWithWindows(l.logs())
				case <-quit.ClickedCh:
					systray.Quit()
					return
				}
			}
		}()
	}
	// systray does not wait for its own exit function, so the server is stopped after it.
	systray.Run(ready, nil)
	server.stop()
}
