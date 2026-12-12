/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit: what the editor does on a Mac besides editing (compiled on macOS only). letitedit.app carries its tool
 * files in Contents/Resources/payload; its setup step puts them into the tools folder (aiRoot) and the editor runs it
 * each time it opens, as a separate process with a small panel while it works (release/macos/package/SETUP.md in the
 * tools sources gives the lines it prints). Also: asking the person to move the app to Applications when it runs from a
 * disk image or a translocated copy, the login shell's PATH for the programs the editor starts, and
 * Uninstall letitedit...
 *
 * A build without a payload (a developer's) runs no setup and offers no removal. A test window (LETITEDIT_QA, or an
 * instance named test-...) runs setup only with LETITEDIT_MAC_SETUP=1; LETITEDIT_MAC_SETUP=off stops it anywhere.
 * LETITEDIT_MAC_LOGIN_SHELL names another login shell, or "off".
 */
#ifndef MACLETITEDIT_H
#define MACLETITEDIT_H

#include <QString>

class QUrl;
class MainWindow;

namespace MacLetitedit {

// The app's own build, YYYYMMDD.N, from its payload's marker; empty in a build without a payload.
QString build();

// True when the app runs from a disk image or a translocated copy: the person was told, and perhaps copied it to
// Applications and opened that. Nothing may be set up from here, so the editor quits.
bool moveToApplicationsFirst();

// Asks the login shell for its PATH, in the background and with a time limit, and puts it (with the usual program
// folders) into this process's environment. An app opened from Finder has none of the person's PATH.
void askLoginShellPath();

// Runs the setup step (with its panel) and adds Uninstall letitedit... to the menu.
void install(MainWindow *window);

// Opens a web address or a file for the person (a test window writes it to LETITEDIT_QA_OPEN_URL_FILE instead).
void openForPerson(const QUrl &url);

} // namespace MacLetitedit

#endif // MACLETITEDIT_H
