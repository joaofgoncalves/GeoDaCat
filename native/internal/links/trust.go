package links

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
)

// Trusted holds the computers the user has agreed to, the one used last first.
type Trusted struct {
	file  string
	Hosts []string `json:"hosts"`
}

func LoadTrusted(folder string) Trusted {
	t := Trusted{file: filepath.Join(folder, "trusted.json")}
	if content, err := os.ReadFile(t.file); err == nil {
		json.Unmarshal(content, &t) // a damaged file means: ask again
	}
	t.Hosts = slices.DeleteFunc(t.Hosts, func(host string) bool { return !hostForm.MatchString(host) })
	return t
}

func (t *Trusted) has(host string) bool { return slices.Contains(t.Hosts, host) }

// add puts a computer first and saves the list.
func (t *Trusted) add(host string) error {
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
