package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestACopyIsFoundAlsoInAContainer(t *testing.T) {
	folder := t.TempDir()
	ours := filepath.Join(folder, "opt", "geodacat")
	other := filepath.Join(folder, "other", "geodacat")
	link := filepath.Join(folder, "geodacat")
	for _, program := range []string{ours, other} {
		if err := os.MkdirAll(filepath.Dir(program), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(program, nil, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Symlink(ours, link); err != nil {
		t.Fatal(err)
	}
	for _, c := range []struct {
		exe, line string // what the system tells about a process; no exe: it does not tell
		want      bool
	}{
		{ours, link + "\x00--background\x00", true},
		{other, link + "\x00", false},
		{"", link + "\x00--background\x00", true},
		{"", ours + "\x00", true},
		{"", "geodacat\x00--background\x00", true},
		{"", other + "\x00", false},
		{"", "/usr/bin/python3\x00-m\x00geodacat\x00", false},
		{"", "", false}, // part of the kernel
	} {
		process := t.TempDir()
		if c.exe != "" {
			if err := os.Symlink(c.exe, filepath.Join(process, "exe")); err != nil {
				t.Fatal(err)
			}
		}
		if err := os.WriteFile(filepath.Join(process, "cmdline"), []byte(c.line), 0o644); err != nil {
			t.Fatal(err)
		}
		if got := isCopy(process, ours); got != c.want {
			t.Errorf("%q %q: %v", c.exe, c.line, got)
		}
	}
}
