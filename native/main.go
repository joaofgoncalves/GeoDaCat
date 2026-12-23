package main

import (
	"flag"
	"log"
	"os"
	"path/filepath"
	"time"

	"fyne.io/systray"

	"geodacat/native/internal/desktop"
)

func main() {
	background := flag.Bool("background", false, "start without opening a window")
	quit := flag.Bool("quit", false, "ask the running copy to quit, then wait for it")
	forget := flag.Bool("forget-passwords", false, "remove the passwords of databases that are kept for this catalogue")
	special := specialFlags()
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
	if special(l) {
		return
	}
	if err := l.prepare(); err != nil {
		fail(err, false)
	}
	running, err := claimOrShow(l, !*background)
	if err != nil {
		fail(err, false)
	}
	if running == nil {
		return
	}
	logToFile(filepath.Join(l.logs(), "launcher.log"))
	run(l, running, !*background)
}

// claimOrShow makes this the running copy, or has the one that runs already show itself. That one
// may be about to start or to end, so a missing answer is no reason to give up at once.
func claimOrShow(l layout, show bool) (*instance, error) {
	for range 50 {
		running, err := claimInstance(l)
		if running != nil || err != nil || !show {
			return running, err
		}
		letComeForward() // the user has clicked us, not the copy that runs already
		if signal(l, "show") {
			return nil, nil
		}
		time.Sleep(100 * time.Millisecond)
	}
	return nil, nil
}

func fail(err error, silent bool) {
	if silent {
		log.Print(err)
	} else {
		desktop.ShowError("GeoDaCat could not start: " + err.Error())
	}
	os.Exit(1)
}

func logToFile(path string) {
	if info, err := os.Stat(path); err == nil && info.Size() > 1_000_000 {
		os.Rename(path, path+".old")
	}
	if file, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, folderMode&0o666); err == nil {
		log.SetOutput(file)
	}
}

func run(l layout, running *instance, openAtStart bool) {
	server := newSupervisor(l)
	server.onQuit = leave
	pane := newPane(l)
	ready := func() {
		systray.SetIcon(icon)
		systray.SetTooltip("GeoDaCat is starting")
		open := systray.AddMenuItem("Open GeoDaCat", "")
		systray.AddSeparator()
		logs := systray.AddMenuItem("Show log files", "")
		quit := systray.AddMenuItem("Quit", "")

		opener := &opener{wanted: openAtStart, open: pane.open, fail: func() {
			// On its own, because the message waits for an answer.
			go desktop.ShowError("GeoDaCat cannot start. It keeps trying.\n\n" + whereLogs(l))
		}}
		server.start(func(url string) {
			if url == "" {
				systray.SetTooltip("GeoDaCat is not running")
			} else {
				systray.SetTooltip("GeoDaCat is running")
			}
			announce(url)
			opener.changed(url)
		}, opener.gaveUp)
		show := opener.show
		systray.SetOnTapped(show)
		go running.listen(show, leave)
		go func() {
			for {
				select {
				case <-open.ClickedCh:
					show()
				case <-logs.ClickedCh:
					desktop.Open(l.logs())
				case <-quit.ClickedCh:
					leave()
					return
				}
			}
		}()
	}
	untilLeft(ready)
	pane.close() // first, so that a map that is open can still be saved
	server.stop()
}
