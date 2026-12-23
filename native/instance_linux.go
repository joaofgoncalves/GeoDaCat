package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// instance is the one running copy for a catalogue. Later starts signal it and leave.
type instance struct {
	lock *os.File // held as long as we live, also after a crash of ours the system frees it
	door net.Listener
}

// where others find the running copy. A home folder may be shared by several computers.
type whereabouts struct {
	Computer string `json:"computer"`
	Door     string `json:"door"`
}

func (l layout) lockFile() string { return filepath.Join(l.data, "launcher.lock") }

// claimInstance returns nil without an error when another copy is already running.
func claimInstance(l layout) (*instance, error) {
	if err := os.MkdirAll(l.data, folderMode); err != nil {
		return nil, err
	}
	lock, err := os.OpenFile(l.lockFile(), os.O_RDWR|os.O_CREATE, 0o600)
	if err != nil {
		return nil, err
	}
	if err := syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		lock.Close()
		if !errors.Is(err, syscall.EWOULDBLOCK) {
			return nil, fmt.Errorf("%s cannot be locked: %w", l.lockFile(), err)
		}
		if there := l.whereabouts(); there.Computer != "" && there.Computer != computer() {
			return nil, fmt.Errorf("it is already running on the computer %s, with the same catalogue", there.Computer)
		}
		return nil, nil
	}
	folder, err := runtimeFolder()
	if err != nil {
		lock.Close()
		return nil, err
	}
	address := filepath.Join(folder, "geodacat-"+l.id()+".sock")
	os.Remove(address) // of a copy that has crashed: we hold the lock
	door, err := net.Listen("unix", address)
	if err != nil {
		lock.Close()
		return nil, err
	}
	os.Chmod(address, 0o600)
	content, _ := json.Marshal(whereabouts{computer(), address})
	if err := errors.Join(lock.Truncate(0), writeAt(lock, content)); err != nil {
		log.Printf("could not write %s: %v", l.lockFile(), err)
	}
	return &instance{lock, door}, nil
}

func writeAt(file *os.File, content []byte) error {
	_, err := file.WriteAt(content, 0)
	return err
}

func computer() string {
	name, _ := os.Hostname()
	return name
}

func (l layout) whereabouts() whereabouts {
	var there whereabouts
	if content, err := os.ReadFile(l.lockFile()); err == nil {
		json.Unmarshal(content, &there)
	}
	return there
}

// runtimeFolder is a folder that only this user can enter.
func runtimeFolder() (string, error) {
	if folder := os.Getenv("XDG_RUNTIME_DIR"); filepath.IsAbs(folder) && isOurs(folder) {
		return folder, nil
	}
	folder := filepath.Join("/tmp", "geodacat-"+strconv.Itoa(os.Getuid()))
	if err := os.Mkdir(folder, 0o700); err != nil && !os.IsExist(err) {
		return "", err
	}
	if !isOurs(folder) { // somebody else has made it first
		return "", fmt.Errorf("%s belongs to somebody else", folder)
	}
	return folder, nil
}

func isOurs(folder string) bool {
	info, err := os.Lstat(folder)
	if err != nil || !info.IsDir() || info.Mode().Perm()&0o077 != 0 {
		return false
	}
	owner, ok := info.Sys().(*syscall.Stat_t)
	return ok && int(owner.Uid) == os.Getuid()
}

// listen calls the functions when another copy asks this one to show itself or quit.
func (i *instance) listen(onShow, onQuit func()) {
	for {
		visitor, err := i.door.Accept()
		if err != nil {
			return
		}
		visitor.SetDeadline(time.Now().Add(2 * time.Second))
		word, _ := bufio.NewReader(visitor).ReadString('\n')
		visitor.Write([]byte("ok\n"))
		visitor.Close()
		switch strings.TrimSpace(word) {
		case "show":
			onShow()
		case "quit":
			onQuit()
			return
		}
	}
}

func signal(l layout, kind string) bool {
	door := l.whereabouts().Door
	if door == "" {
		return false
	}
	visitor, err := net.DialTimeout("unix", door, 2*time.Second)
	if err != nil {
		return false
	}
	defer visitor.Close()
	visitor.SetDeadline(time.Now().Add(5 * time.Second))
	if _, err := visitor.Write([]byte(kind + "\n")); err != nil {
		return false
	}
	answer, _ := bufio.NewReader(visitor).ReadString('\n')
	return answer == "ok\n"
}

func isRunning(l layout) bool {
	lock, err := os.Open(l.lockFile())
	if err != nil {
		return false
	}
	defer lock.Close()
	err = syscall.Flock(int(lock.Fd()), syscall.LOCK_SH|syscall.LOCK_NB)
	return errors.Is(err, syscall.EWOULDBLOCK)
}

// quitRunningCopy asks the copy of this user to quit and waits for it.
func quitRunningCopy(l layout, patience time.Duration) error {
	if !isRunning(l) {
		return nil
	}
	if there := l.whereabouts(); there.Computer != "" && there.Computer != computer() {
		return fmt.Errorf("GeoDaCat runs on the computer %s", there.Computer)
	}
	if !signal(l, "quit") {
		return errors.New("GeoDaCat does not answer")
	}
	for deadline := time.Now().Add(patience); time.Now().Before(deadline); time.Sleep(100 * time.Millisecond) {
		if !isRunning(l) {
			return nil
		}
	}
	return errors.New("GeoDaCat did not quit in time")
}

// quitForEveryone is what the packages ask, as root, before they replace or remove the program.
func quitForEveryone(patience time.Duration) error {
	ourselves, err := os.Executable()
	if err != nil {
		return err
	}
	running := func() []int {
		var found []int
		entries, _ := os.ReadDir("/proc")
		for _, entry := range entries {
			process, err := strconv.Atoi(entry.Name())
			if err != nil || process == os.Getpid() {
				continue
			}
			if isCopy(filepath.Join("/proc", entry.Name()), ourselves) {
				found = append(found, process)
			}
		}
		return found
	}
	for _, process := range running() {
		syscall.Kill(process, syscall.SIGTERM)
	}
	for deadline := time.Now().Add(patience); time.Now().Before(deadline); time.Sleep(200 * time.Millisecond) {
		if len(running()) == 0 {
			return nil
		}
	}
	return errors.New("GeoDaCat did not quit in time")
}

// isCopy says whether a process runs this program. In a container not even root may see which file
// that is. There the command line tells, which everybody can read.
func isCopy(process, ourselves string) bool {
	if target, err := os.Readlink(filepath.Join(process, "exe")); err == nil {
		return target == ourselves
	}
	line, err := os.ReadFile(filepath.Join(process, "cmdline"))
	command, _, _ := strings.Cut(string(line), "\x00")
	if err != nil || filepath.Base(command) != filepath.Base(ourselves) {
		return false
	}
	target, err := filepath.EvalSymlinks(command)
	return err != nil || target == ourselves // started without a path, or by the link in /usr/bin
}

// endWithUs has nothing to do: the server stops when its input closes, which the system does when
// we die, and its readers watch the server.
func endWithUs(*os.Process, bool) error { return nil }

// endRest ends what a crashed server has left behind, before the next one starts.
func endRest(process *os.Process) { syscall.Kill(-process.Pid, syscall.SIGKILL) }
