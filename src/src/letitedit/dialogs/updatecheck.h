/*
 * Copyright (c) 2026 Meltytech, LLC
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */

#ifndef UPDATECHECK_H
#define UPDATECHECK_H

// At most once a day the main profile reads https://letitedit.app/latest.json. Windows reads the
// top-level release, Linux reads its "linux" object and macOS its "mac" object, each comparing against its own
// installed package.
// A newer release adds a quiet status note and a Help menu entry. Preferences and the last check
// live in <appdata>/update-check.json. Test windows can name a stand-in with LETITEDIT_UPDATE_URL.

#include <QString>

class QWidget;
class QMenu;

namespace UpdateCheck {

QString updateUrl();
// "20261201.1" newer than "20261124.3"; false when either isn't a build name
bool isNewer(const QString &latest, const QString &mine);
// Help menu: Check for updates, Check for updates automatically
void addMenuItems(QWidget *window, QMenu *help);
// 30 s after start (then hourly while open): checks when the setting is on and a day has passed since the last check
void startDaily(QWidget *window);

} // namespace UpdateCheck

#endif // UPDATECHECK_H
