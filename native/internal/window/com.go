//go:build windows

package window

import (
	"fmt"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

// unknown is any object of the web view. Its functions are called by their place in its table,
// which Microsoft never changes for an interface with a published identifier.
type unknown struct{ table *[80]uintptr }

const (
	queryInterface = 0
	addRef         = 1
	release        = 2
)

//go:uintptrescapes
func (u *unknown) call(place int, arguments ...uintptr) error {
	all := append([]uintptr{uintptr(unsafe.Pointer(u))}, arguments...)
	result, _, _ := syscall.SyscallN(u.table[place], all...)
	if int32(result) < 0 {
		return fmt.Errorf("function %d of the web view answered 0x%08x", place, uint32(result))
	}
	return nil
}

// as asks for a newer interface of the same object. An old runtime does not have it.
func (u *unknown) as(id string) (*unknown, error) {
	guid, err := windows.GUIDFromString(id)
	if err != nil {
		return nil, err
	}
	var found *unknown
	err = u.call(queryInterface, uintptr(unsafe.Pointer(&guid)), uintptr(unsafe.Pointer(&found)))
	return found, err
}

// object reads a property that is an object.
func (u *unknown) object(place int) (*unknown, error) {
	var found *unknown
	err := u.call(place, uintptr(unsafe.Pointer(&found)))
	return found, err
}

// text reads a property that is a text.
func (u *unknown) text(place int) string {
	var found *uint16
	if u.call(place, uintptr(unsafe.Pointer(&found))) != nil || found == nil {
		return ""
	}
	defer windows.CoTaskMemFree(unsafe.Pointer(found))
	return windows.UTF16PtrToString(found)
}

// number reads a property that is a whole number or a yes or no.
func (u *unknown) number(place int) int32 {
	var found int32
	u.call(place, uintptr(unsafe.Pointer(&found)))
	return found
}

func (u *unknown) callText(place int, text string) error {
	pointer, err := windows.UTF16PtrFromString(text)
	if err != nil {
		return err
	}
	return u.call(place, uintptr(unsafe.Pointer(pointer)))
}

// handler is an object of ours that the web view calls when something happened.
type handler struct {
	table *handlerTable
	id    windows.GUID
	run   func(first uintptr, second *unknown)
}

type handlerTable struct{ queryInterface, addRef, release, invoke uintptr }

var (
	handlers = handlerTable{
		queryInterface: windows.NewCallback(func(h *handler, id *windows.GUID, out **handler) uintptr {
			if *id == h.id || *id == (windows.GUID{Data4: [8]byte{0xc0, 0, 0, 0, 0, 0, 0, 0x46}}) {
				*out = h
				return 0
			}
			*out = nil
			return 0x80004002 // E_NOINTERFACE
		}),
		addRef:  windows.NewCallback(func(*handler) uintptr { return 2 }),
		release: windows.NewCallback(func(*handler) uintptr { return 1 }),
		invoke: windows.NewCallback(func(h *handler, first uintptr, second *unknown) uintptr {
			h.run(first, second)
			return 0
		}),
	}
	kept []*handler // the web view holds them where Go cannot see it, so they live as long as we do
)

func newHandler(id string, run func(first uintptr, second *unknown)) uintptr {
	guid, err := windows.GUIDFromString(id)
	if err != nil {
		panic(err) // a typing error in this package
	}
	h := &handler{table: &handlers, id: guid, run: run}
	kept = append(kept, h)
	return uintptr(unsafe.Pointer(h))
}
