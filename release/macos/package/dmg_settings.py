# dmgbuild's settings for letitedit's Mac disk image (make-dmg.sh): the app beside a link to Applications, laid out by
# writing the window's settings directly, so no Finder window opens on the build Mac. dmgbuild passes `defines`.
import os

app = defines['app']                                    # noqa: F821 (given by dmgbuild)
files = [app]
symlinks = {'Applications': '/Applications'}
icon = os.path.join(app, 'Contents', 'Resources', 'letitedit.icns')    # the volume's icon
format = 'ULMO'                                         # lzma
filesystem = 'APFS'
default_view = 'icon-view'
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
window_rect = ((200, 160), (560, 360))
icon_size = 112
text_size = 13
arrange_by = None
icon_locations = {os.path.basename(app): (140, 170), 'Applications': (420, 170)}
