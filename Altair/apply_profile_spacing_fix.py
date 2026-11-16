"""Apply a minimal, reversible Altair profile banner spacing fix.

Run from the Django project folder containing manage.py:
    python apply_profile_spacing_fix.py

Only changes the profile-detail stylesheet and its cache version in the template.
"""
from pathlib import Path
import re
import shutil
import sys

ROOT = Path.cwd()
CSS = ROOT / 'users' / 'static' / 'users' / 'profile_detail.css'
TEMPLATE = ROOT / 'users' / 'templates' / 'users' / 'profile_detail.html'
START = '/* Altair: tighter profile banner-to-cards spacing */'
RULE = f'''\n{START}\n.profile-page .profile-columns {{\n    margin-top: 16px;\n}}\n\n@media (max-width: 1000px) {{\n    .profile-page .profile-columns {{\n        margin-top: 16px;\n    }}\n}}\n'''

if not (ROOT / 'manage.py').exists():
    sys.exit('ERROR: Open a terminal in the folder containing manage.py, then run this script again.')
for item in (CSS, TEMPLATE):
    if not item.exists():
        sys.exit(f'ERROR: File not found: {item}. No files were changed.')

css_text = CSS.read_text(encoding='utf-8')
template_text = TEMPLATE.read_text(encoding='utf-8')

if START in css_text:
    print('Profile CSS override already present; leaving it unchanged.')
    changed_css = False
else:
    backup = CSS.with_suffix(CSS.suffix + '.before_profile_spacing_fix.bak')
    if not backup.exists():
        shutil.copy2(CSS, backup)
        print(f'Saved CSS backup: {backup.relative_to(ROOT)}')
    CSS.write_text(css_text.rstrip() + '\n' + RULE, encoding='utf-8')
    print('Applied 16px banner-to-cards spacing override.')
    changed_css = True

# Bust browser cache by incrementing ONLY the profile detail CSS version.
pattern = r'(\{%\s*static\s+[\'\"]users/profile_detail\.css[\'\"]\s*%\}\?v=)(\d+)'
match = re.search(pattern, template_text)
if changed_css and match:
    replacement = match.group(1) + str(int(match.group(2)) + 1)
    amended = template_text[:match.start()] + replacement + template_text[match.end():]
    backup = TEMPLATE.with_suffix(TEMPLATE.suffix + '.before_profile_spacing_fix.bak')
    if not backup.exists():
        shutil.copy2(TEMPLATE, backup)
        print(f'Saved HTML backup: {backup.relative_to(ROOT)}')
    TEMPLATE.write_text(amended, encoding='utf-8')
    print(f'Updated CSS cache version from v={match.group(2)} to v={int(match.group(2)) + 1}.')
elif changed_css:
    print('NOTE: No ?v= cache version found. In your browser, press Ctrl+Shift+R.')

print('Done. Refresh your profile page with Ctrl+Shift+R.')
