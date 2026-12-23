//go:build windows

package window

import (
	"fmt"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32 = windows.NewLazySystemDLL("user32.dll")
	gdi32  = windows.NewLazySystemDLL("gdi32.dll")
	dwmapi = windows.NewLazySystemDLL("dwmapi.dll")

	registerClass     = user32.NewProc("RegisterClassExW")
	createWindow      = user32.NewProc("CreateWindowExW")
	destroyWindow     = user32.NewProc("DestroyWindow")
	defWindowProc     = user32.NewProc("DefWindowProcW")
	getMessage        = user32.NewProc("GetMessageW")
	translateMessage  = user32.NewProc("TranslateMessage")
	dispatchMessage   = user32.NewProc("DispatchMessageW")
	postQuitMessage   = user32.NewProc("PostQuitMessage")
	postMessage       = user32.NewProc("PostMessageW")
	sendMessage       = user32.NewProc("SendMessageW")
	sendTimeout       = user32.NewProc("SendMessageTimeoutW")
	findWindowByClass = user32.NewProc("FindWindowW")
	showWindow        = user32.NewProc("ShowWindow")
	setWindowPos      = user32.NewProc("SetWindowPos")
	getWindowPlace    = user32.NewProc("GetWindowPlacement")
	setWindowPlace    = user32.NewProc("SetWindowPlacement")
	getClientRect     = user32.NewProc("GetClientRect")
	getWindowRect     = user32.NewProc("GetWindowRect")
	setWindowText     = user32.NewProc("SetWindowTextW")
	setForeground     = user32.NewProc("SetForegroundWindow")
	allowForeground   = user32.NewProc("AllowSetForegroundWindow")
	isIconicProc      = user32.NewProc("IsIconic")
	isZoomedProc      = user32.NewProc("IsZoomed")
	getDpi            = user32.NewProc("GetDpiForWindow")
	metricsForDpi     = user32.NewProc("GetSystemMetricsForDpi")
	setLayered        = user32.NewProc("SetLayeredWindowAttributes")
	invalidate        = user32.NewProc("InvalidateRect")
	beginPaint        = user32.NewProc("BeginPaint")
	endPaint          = user32.NewProc("EndPaint")
	fillRect          = user32.NewProc("FillRect")
	drawText          = user32.NewProc("DrawTextW")
	trackMouse        = user32.NewProc("TrackMouseEvent")
	loadImage         = user32.NewProc("LoadImageW")
	loadCursor        = user32.NewProc("LoadCursorW")
	setTimer          = user32.NewProc("SetTimer")
	killTimer         = user32.NewProc("KillTimer")
	getMonitorInfo    = user32.NewProc("GetMonitorInfoW")
	monitorOf         = user32.NewProc("MonitorFromWindow")
	getSystemMenu     = user32.NewProc("GetSystemMenu")
	trackPopup        = user32.NewProc("TrackPopupMenu")

	createSolidBrush = gdi32.NewProc("CreateSolidBrush")
	createFont       = gdi32.NewProc("CreateFontW")
	selectObject     = gdi32.NewProc("SelectObject")
	deleteObject     = gdi32.NewProc("DeleteObject")
	setTextColor     = gdi32.NewProc("SetTextColor")
	setBkMode        = gdi32.NewProc("SetBkMode")
	getTextFace      = gdi32.NewProc("GetTextFaceW")

	dwmSetAttribute = dwmapi.NewProc("DwmSetWindowAttribute")
)

const (
	wmCreate        = 0x0001
	wmDestroy       = 0x0002
	wmMove          = 0x0003
	wmSize          = 0x0005
	wmActivate      = 0x0006
	wmSetFocus      = 0x0007
	wmPaint         = 0x000F
	wmClose         = 0x0010
	wmEraseBkgnd    = 0x0014
	wmGetMinMax     = 0x0024
	wmCopyData      = 0x004A
	wmNcCalcSize    = 0x0083
	wmNcHitTest     = 0x0084
	wmNcMouseMove   = 0x00A0
	wmNcLButtonDown = 0x00A1
	wmNcLButtonUp   = 0x00A2
	wmNcLDouble     = 0x00A3
	wmSysCommand    = 0x0112
	wmTimer         = 0x0113
	wmNcMouseLeave  = 0x02A2
	wmDpiChanged    = 0x02E0
	wmSettingChange = 0x001A

	htClient   = 1
	htCaption  = 2
	htMinimise = 8
	htMaximise = 9
	htTop      = 12
	htTopRight = 14
	htClose    = 20

	scMinimise = 0xF020
	scMaximise = 0xF030
	scRestore  = 0xF120

	swShow          = 5
	swShowMaximised = 3
	swShowNormal    = 1
	swRestore       = 9

	swpNoSize       = 0x0001
	swpNoMove       = 0x0002
	swpNoZOrder     = 0x0004
	swpNoActivate   = 0x0010
	swpFrameChanged = 0x0020
	swpShowWindow   = 0x0040
	swpHideWindow   = 0x0080

	wsOverlapped = 0x00CF0000
	wsClipChild  = 0x02000000
	wsChild      = 0x40000000
	wsVisible    = 0x10000000
	wsClipSibl   = 0x04000000

	wsExLayered       = 0x00080000
	wsExNoRedirection = 0x00200000

	useDefault   = 0x80000000
	anyProcess   = ^uintptr(0)
	smCySizeFr   = 33
	smCxPaddedBo = 92
)

type wndClass struct {
	size, style             uint32
	proc                    uintptr
	classExtra, windowExtra int32
	instance, icon          windows.Handle
	cursor, background      windows.Handle
	menu, name              *uint16
	smallIcon               windows.Handle
}

type point struct{ x, y int32 }

type message struct {
	window     windows.HWND
	kind       uint32
	wide, long uintptr
	time       uint32
	at         point
	_          uint32
}

type placement struct {
	size, flags, show uint32
	min, max          point
	normal            windows.Rect
}

type minMax struct{ reserved, maxSize, maxPosition, minTrack, maxTrack point }

type monitorInfo struct {
	size          uint32
	whole, inside windows.Rect
	flags         uint32
}

type copied struct {
	kind uintptr
	size uint32
	data *byte
}

type paint struct {
	context         windows.Handle
	erase           int32
	area            windows.Rect
	restore, update int32
	reserved        [32]byte
}

type mouseTrack struct {
	size, flags uint32
	window      windows.HWND
	hover       uint32
}

func isIconic(h windows.HWND) bool { yes, _, _ := isIconicProc.Call(uintptr(h)); return yes != 0 }
func isZoomed(h windows.HWND) bool { yes, _, _ := isZoomedProc.Call(uintptr(h)); return yes != 0 }

func loop() {
	var m message
	for {
		more, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(more) <= 0 {
			return
		}
		translateMessage.Call(uintptr(unsafe.Pointer(&m)))
		dispatchMessage.Call(uintptr(unsafe.Pointer(&m)))
	}
}

func findWindow(class string) windows.HWND {
	name, err := windows.UTF16PtrFromString(class)
	if err != nil {
		return 0
	}
	found, _, _ := findWindowByClass.Call(uintptr(unsafe.Pointer(name)), 0)
	return windows.HWND(found)
}

// send gives a text to a window of another process. It does not wait forever for a busy one.
func send(target windows.HWND, kind uintptr, text string) {
	bytes := append([]byte(text), 0)
	content := copied{kind: kind, size: uint32(len(bytes)), data: &bytes[0]}
	const abortIfHung, patience = 2, 3000
	sendTimeout.Call(uintptr(target), wmCopyData, 0, uintptr(unsafe.Pointer(&content)), abortIfHung, patience, 0)
}

func newWindow(class string, extended, style uint32, parent windows.HWND, proc uintptr, title string) (windows.HWND, error) {
	name, err := windows.UTF16PtrFromString(class)
	if err != nil {
		return 0, err
	}
	text, _ := windows.UTF16PtrFromString(title)
	var module windows.Handle
	if err := windows.GetModuleHandleEx(0, nil, &module); err != nil {
		return 0, err
	}
	const arrow, imageIcon, defaultSize, shared = 32512, 1, 0x40, 0x8000
	cursor, _, _ := loadCursor.Call(0, arrow)
	app, _ := windows.UTF16PtrFromString("APP")
	large, _, _ := loadImage.Call(uintptr(module), uintptr(unsafe.Pointer(app)), imageIcon, 0, 0, defaultSize|shared)
	small, _, _ := loadImage.Call(uintptr(module), uintptr(unsafe.Pointer(app)), imageIcon, 16, 16, shared)
	definition := wndClass{proc: proc, instance: module, cursor: windows.Handle(cursor),
		icon: windows.Handle(large), smallIcon: windows.Handle(small), name: name}
	definition.size = uint32(unsafe.Sizeof(definition))
	if atom, _, err := registerClass.Call(uintptr(unsafe.Pointer(&definition))); atom == 0 {
		return 0, fmt.Errorf("the class of the window: %w", err)
	}
	handle, _, err := createWindow.Call(uintptr(extended), uintptr(unsafe.Pointer(name)), uintptr(unsafe.Pointer(text)),
		uintptr(style), useDefault, useDefault, useDefault, useDefault, uintptr(parent), 0, uintptr(module), 0)
	if handle == 0 {
		return 0, fmt.Errorf("the window could not be made: %w", err)
	}
	return windows.HWND(handle), nil
}
