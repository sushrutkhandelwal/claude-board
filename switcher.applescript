-- Selects one Terminal tab by clicking its entry in Terminal's Window menu.
-- Terminal's own scripting can't switch native tabs, so this small app holds
-- the Accessibility permission instead of Terminal itself.
--
-- The target file has three lines: the tab's full title, "folder — ", and the
-- session title without its spinner symbol (which changes while Claude works).
on run
	set dir to (POSIX path of (path to library folder from user domain)) & "Caches/claude-sessions/"
	set lns to paragraphs of (do shell script "cat " & quoted form of (dir & "target"))
	set exactName to item 1 of lns
	set prefix to item 2 of lns
	set core to item 3 of lns
	tell application "Terminal" to activate
	tell application "System Events" to tell process "Terminal"
		set windowMenu to menu "Window" of menu bar 1
		set names to name of every menu item of windowMenu
		set AppleScript's text item delimiters to linefeed
		do shell script "printf %s " & quoted form of (names as text) & " > " & quoted form of (dir & "menu.txt")
		set AppleScript's text item delimiters to ""
		set chosen to 0
		set loose to 0
		set looseCount to 0
		repeat with i from 1 to count of names
			set n to item i of names
			if n is not missing value then
				if n is exactName then
					set chosen to i
					exit repeat
				end if
				if n starts with prefix then
					if core is not "" and n contains core then set chosen to i
					set loose to i
					set looseCount to looseCount + 1
				end if
			end if
		end repeat
		if chosen is 0 and looseCount is 1 then set chosen to loose
		if chosen is not 0 then click (menu item chosen of windowMenu)
	end tell
end run
