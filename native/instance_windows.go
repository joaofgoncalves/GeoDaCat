package main

import (
	"errors"
	"fmt"
	"os"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// instance is the one running copy for a catalogue. Later starts signal it and leave.
type instance struct {
	mutex      windows.Handle
	show, quit windows.Handle
}

func objectName(l layout, kind string) *uint16 {
	name, _ := windows.UTF16PtrFromString(fmt.Sprintf(`Local\GeoDaCat-%s-%s`, l.id(), kind))
	return name
}

// claimInstance returns nil without an error when another copy is already running.
func claimInstance(l layout) (*instance, error) {
	mutex, err := windows.CreateMutex(nil, false, objectName(l, "running"))
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		windows.CloseHandle(mutex)
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	show, err := windows.CreateEvent(nil, 0, 0, objectName(l, "show"))
	if err != nil {
		return nil, err
	}
	quit, err := windows.CreateEvent(nil, 0, 0, objectName(l, "quit"))
	if err != nil {
		return nil, err
	}
	return &instance{mutex: mutex, show: show, quit: quit}, nil
}

// listen calls the functions when another copy asks this one to show itself or quit.
func (i *instance) listen(onShow, onQuit func()) {
	for {
		event, err := windows.WaitForMultipleObjects([]windows.Handle{i.show, i.quit}, false, windows.INFINITE)
		if err != nil {
			return
		}
		if event == windows.WAIT_OBJECT_0 {
			onShow()
		} else {
			onQuit()
			return
		}
	}
}

func signal(l layout, kind string) bool {
	event, err := windows.OpenEvent(windows.EVENT_MODIFY_STATE, false, objectName(l, kind))
	if err != nil {
		return false
	}
	defer windows.CloseHandle(event)
	return windows.SetEvent(event) == nil
}

func isRunning(l layout) bool {
	mutex, err := windows.OpenMutex(windows.SYNCHRONIZE, false, objectName(l, "running"))
	if err != nil {
		return false
	}
	windows.CloseHandle(mutex)
	return true
}

// quitRunningCopy is used by the installer, which cannot replace files in use.
func quitRunningCopy(l layout, patience time.Duration) error {
	if !signal(l, "quit") {
		return nil
	}
	for deadline := time.Now().Add(patience); time.Now().Before(deadline); time.Sleep(100 * time.Millisecond) {
		if !isRunning(l) {
			return nil
		}
	}
	return errors.New("GeoDaCat did not quit in time")
}

// endWithUs makes Windows end the process when we die. Otherwise a crash would leave it behind and
// block the next update. What the process starts ends too, unless it is not ours, such as the
// browser of the user.
func endWithUs(process *os.Process, alone bool) error {
	job, err := windows.CreateJobObject(nil, nil) // kept open on purpose: closing it ends the process
	if err != nil {
		return err
	}
	limits := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	limits.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if alone {
		limits.BasicLimitInformation.LimitFlags |= windows.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK
	}
	if _, err := windows.SetInformationJobObject(job, windows.JobObjectExtendedLimitInformation,
		uintptr(unsafe.Pointer(&limits)), uint32(unsafe.Sizeof(limits))); err != nil {
		return err
	}
	handle, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(process.Pid))
	if err != nil {
		return err
	}
	defer windows.CloseHandle(handle)
	return windows.AssignProcessToJobObject(job, handle)
}

// endRest has nothing to do: Windows ends what belongs to a job.
func endRest(*os.Process) {}
