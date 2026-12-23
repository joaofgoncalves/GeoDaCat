package links

import (
	"errors"
	"net/url"
	"regexp"
	"strings"
)

// Any website can call a link, so nothing in it is taken for granted.
var (
	hostForm = regexp.MustCompile(`^[a-z0-9_]([a-z0-9._-]{0,252}[a-z0-9_])?(:[0-9]{1,5})?$`)
	uidForm  = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	// A share, a folder on it, and no characters that Windows does not allow in names.
	shareForm = regexp.MustCompile(`^\\\\([\p{L}\p{N}_][\p{L}\p{N}._-]*)(\\[^\\/:*?"<>|\x00-\x1f]+)+$`)
)

type link struct {
	host string // with port, as in the address of the browser
	uid  string
}

// parseLink reads geodacat://open/HOST:PORT/ID. The link never holds a path.
func parseLink(text string) (link, error) {
	bad := errors.New("this link is not valid")
	address, err := url.Parse(text)
	if err != nil || address.Scheme != "geodacat" || address.Host != "open" ||
		address.User != nil || address.RawQuery != "" || address.Fragment != "" {
		return link{}, bad
	}
	parts := strings.Split(strings.Trim(strings.ToLower(address.Path), "/"), "/")
	if len(parts) != 2 || !hostForm.MatchString(parts[0]) || !uidForm.MatchString(parts[1]) {
		return link{}, bad
	}
	return link{host: parts[0], uid: parts[1]}, nil
}

// shareOf returns the computer a network path leads to, or an error for anything else,
// such as a path on this computer.
func shareOf(path string) (string, error) {
	found := shareForm.FindStringSubmatch(path)
	if found == nil {
		return "", errors.New("the answer is not a network path")
	}
	for _, part := range strings.Split(path, `\`) {
		if part == ".." || part == "." {
			return "", errors.New("the answer is not a network path")
		}
	}
	return found[1], nil
}
