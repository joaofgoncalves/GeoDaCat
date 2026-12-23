package main

import (
	_ "embed"
	"flag"
	"fmt"
	"log"
	"os"
	signals "os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"

	"fyne.io/systray"

	"geodacat/native/internal/desktop"
	"geodacat/native/internal/links"
)

//go:embed winres/icon.png
var icon []byte

func specialFlags() func(layout) bool {
	everyone := flag.Bool("quit-for-everyone", false, "ask the copies of all users to quit, for the package manager")
	return func(l layout) bool {
		if *everyone {
			if err := quitForEveryone(25 * time.Second); err != nil {
				fail(err, true)
			}
			return true
		}
		if link := flag.Arg(0); strings.HasPrefix(link, "geodacat:") {
			followLink(l, link)
			return true
		}
		if flag.NArg() > 0 {
			fmt.Fprintf(os.Stderr, "GeoDaCat does not know %q. Try --help.\n", flag.Arg(0))
			os.Exit(2)
		}
		return false
	}
}

// followLink shows a file of a catalogue on another computer, after a click on "Open folder" there.
func followLink(l layout, link string) {
	folder, err := os.UserConfigDir()
	if err == nil {
		known := links.LoadTrusted(filepath.Join(folder, "GeoDaCat"))
		err = links.Follow(link, known, func(path string) error {
			cmd := l.command("show-place", path)
			cmd.Dir = "/"
			said, err := cmd.CombinedOutput()
			if err != nil && len(said) > 0 {
				return fmt.Errorf("%s", strings.TrimSpace(string(said)))
			}
			return err
		})
	}
	if err != nil {
		desktop.ShowError(err.Error())
		os.Exit(1)
	}
}

func letComeForward() {}

func whereLogs(l layout) string { return "The log files say why:\n" + l.logs() }

// announce tells somebody who has started us in a terminal, perhaps on a computer without a screen.
func announce(url string) {
	if url == "" || !isTerminal(os.Stdout) {
		return
	}
	fmt.Printf("GeoDaCat is running at %s\nPress Ctrl+C to quit.\n", url)
	if !desktop.HasScreen() && os.Getenv("SSH_CONNECTION") != "" {
		port := url[strings.LastIndex(url, ":")+1:]
		fmt.Printf("To use it on your own computer, connect with: ssh -L %s:127.0.0.1:%s %s\n", port, port, computer())
	}
}

func isTerminal(file *os.File) bool {
	info, err := file.Stat()
	return err == nil && info.Mode()&os.ModeCharDevice != 0 && info.Name() != "null"
}

var (
	left  = make(chan struct{})
	once  sync.Once
	leave = func() { once.Do(func() { close(left) }) }
)

// untilLeft shows the icon where the desktop has a place for one, and returns when it is time to go:
// after Quit, Ctrl+C, or when the user signs out.
func untilLeft(ready func()) {
	asked := make(chan os.Signal, 1)
	wanted := []os.Signal{syscall.SIGTERM, syscall.SIGINT}
	if !signals.Ignored(syscall.SIGHUP) { // nohup
		wanted = append(wanted, syscall.SIGHUP)
	}
	signals.Notify(asked, wanted...)
	go func() {
		<-asked
		leave()
	}()
	if desktop.HasBus() {
		go showIcon(ready)
	} else {
		ready()
	}
	<-left
}

// showIcon never returns while we run. It is not waited for: without its desktop it may hang or fail.
func showIcon(ready func()) {
	defer func() {
		if problem := recover(); problem != nil {
			log.Printf("the icon: %v", problem)
		}
	}()
	systray.SetTitle("GeoDaCat")
	systray.Run(ready, nil)
}
