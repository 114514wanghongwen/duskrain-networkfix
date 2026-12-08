#!/bin/sh
set -eu

# This runs inside the existing Cage Debian guest, not on the Windows host.
test -f /etc/claude-cage/environment
config=/etc/fonts/conf.d/99-duskrain-color-emoji.conf
scratch=$(mktemp -d)
trap 'rm -f "$scratch/emoji.conf" "$scratch/fonts.conf"; rmdir "$scratch"' EXIT

python3 - >"$scratch/emoji.conf" <<'PY'
import subprocess


def charset(family):
    fields = subprocess.check_output(['fc-match', '-f', '%{charset}', family], text=True)
    characters = set()
    for field in fields.split():
        ends = [int(part, 16) for part in field.split('-')]
        characters.update(range(ends[0], ends[-1] + 1))
    return characters


# Emoticons have emoji presentation. Override only glyphs also in DejaVu Sans.
overlap = charset('DejaVu Sans') & charset('Noto Color Emoji') & set(range(0x1F600, 0x1F650))
if 0x1F600 not in overlap:
    raise SystemExit('Expected DejaVu Sans and Noto Color Emoji glyph coverage is absent')

print('<?xml version="1.0"?>')
print('<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">')
print('<fontconfig>')
for codepoint in sorted(overlap):
    print('  <match target="pattern">')
    print(f'    <test name="charset" compare="contains" qual="any"><charset><int>0x{codepoint:x}</int></charset></test>')
    print('    <edit name="family" mode="prepend_first" binding="strong"><string>Noto Color Emoji</string></edit>')
    print('  </match>')
print('</fontconfig>')
PY

case ${1:-apply} in
    apply)
        if [ -e "$config" ] && ! cmp -s "$scratch/emoji.conf" "$config"; then
            printf 'Existing DuskRain font rule differs and was kept.\n' >&2
            exit 1
        fi
        cat >"$scratch/fonts.conf" <<EOF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <include>/etc/fonts/fonts.conf</include>
  <include>$scratch/emoji.conf</include>
</fontconfig>
EOF
        for pattern in 'sans-serif:charset=0041' 'sans-serif:lang=ko' 'sans-serif:lang=zh-cn'; do
            original=$(fc-match -f '%{family}' "$pattern")
            trial=$(FONTCONFIG_FILE="$scratch/fonts.conf" fc-match -f '%{family}' "$pattern")
            test "$trial" = "$original"
        done
        trial=$(FONTCONFIG_FILE="$scratch/fonts.conf" fc-match -f '%{family}' 'sans-serif:charset=1f600')
        test "$trial" = 'Noto Color Emoji'
        if [ ! -e "$config" ]; then
            sudo -n install -m 644 "$scratch/emoji.conf" "$config"
        fi
        ;;
    rollback)
        if [ -e "$config" ]; then
            cmp -s "$scratch/emoji.conf" "$config"
            sudo -n rm -- "$config"
        fi
        ;;
    check) ;;
    *) printf 'Usage: %s [apply|check|rollback]\n' "$0" >&2; exit 2 ;;
esac

for pattern in 'sans-serif:charset=1f600' 'sans-serif:charset=1f602' 'sans-serif:charset=1fae0' \
    'sans-serif:charset=0041' 'sans-serif:lang=ko' 'sans-serif:lang=zh-cn'; do
    printf '%s => ' "$pattern"
    fc-match -f '%{family}\n' "$pattern"
done
