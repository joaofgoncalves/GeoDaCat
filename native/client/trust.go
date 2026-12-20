package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
)

// trusted holds the computers the user has agreed to, the one used last first.
type trusted struct {
	file  string
	Hosts []string `json:"hosts"`
}

func loadTrusted(folder string) trusted {
	t := trusted{file: filepath.Join(folder, "trusted.json")}
	if content, err := os.ReadFile(t.file); err == nil {
		json.Unmarshal(content, &t) // a damaged file means: ask again
	}
	t.Hosts = slices.DeleteFunc(t.Hosts, func(host string) bool { return !hostForm.MatchString(host) })
	return t
}

func (t *trusted) has(host string) bool { return slices.Contains(t.Hosts, host) }

// add puts a computer first and saves the list.
func (t *trusted) add(host string) error {
	rest := slices.DeleteFunc(slices.Clone(t.Hosts), func(h string) bool { return h == host })
	t.Hosts = append([]string{host}, rest...)
	content, err := json.Marshal(t)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(t.file), 0o755); err != nil {
		return err
	}
	return os.WriteFile(t.file, content, 0o644)
}
