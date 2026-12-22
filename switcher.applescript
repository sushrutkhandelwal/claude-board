-- Selects one Terminal tab by clicking its entry in Terminal's Window menu.
-- Terminal's own scripting can't switch native tabs, so this small app holds
-- the Accessibility permission instead of Terminal itself.
--
-- The target file has four lines: the tab's full title, "folder — ", the session
-- title without its spinner symbol (which changes while Claude works), and a
-- request id. The result file gets the request id, what happened (clicked,
-- ambiguous, notfound, denied or error) and a detail, so the page can say so.
on run
	set dir to (POSIX path of (path to library folder from user domain)) & "Caches/claude-board/"
	set lns to paragraphs of (do shell script "cat " & quoted form of (dir & "target"))
	set exactName to item 1 of lns
	set prefix to item 2 of lns
	set core to item 3 of lns
	set nonce to ""
	if (count of lns) ≥ 4 then set nonce to item 4 of lns
	set outcome to "notfound"
	set detail to ""
	try
		tell application "Terminal" to activate
		tell application "System Events" to tell process "Terminal"
			set windowMenu to menu "Window" of menu bar 1
			set names to name of every menu item of windowMenu
			set AppleScript's text item delimiters to linefeed
			do shell script "printf %s " & quoted form of (names as text) & " > " & quoted form of (dir & "menu.txt")
			set AppleScript's text item delimiters to ""
			set exactAt to 0
			set exactCount to 0
			set coreAt to 0
			set coreCount to 0
			set looseAt to 0
			set looseCount to 0
			repeat with i from 1 to count of names
				set n to item i of names
				if n is not missing value then
					if n is exactName then
						if exactAt is 0 then set exactAt to i
						set exactCount to exactCount + 1
					end if
					if n starts with prefix then
						if core is not "" and n contains core then
							set coreAt to i
							set coreCount to coreCount + 1
						end if
						set looseAt to i
						set looseCount to looseCount + 1
					end if
				end if
			end repeat
			set chosen to 0
			if exactCount is 1 then
				set chosen to exactAt
			else if exactCount > 1 then
				set outcome to "ambiguous"
			else if coreCount is 1 then
				set chosen to coreAt
			else if coreCount > 1 then
				set outcome to "ambiguous"
			else if looseCount is 1 then
				set chosen to looseAt
			else if looseCount > 1 then
				set outcome to "ambiguous"
			end if
			if chosen is not 0 then
				click (menu item chosen of windowMenu)
				set outcome to "clicked"
				set detail to item chosen of names
			end if
		end tell
	on error errMsg number errNum
		if errNum is -1719 or errNum is -25211 or errNum is -1743 or errMsg contains "assistive" or errMsg contains "not allowed" then
			set outcome to "denied"
		else
			set outcome to "error"
		end if
		set detail to errMsg
	end try
	set tmp to dir & "result.tmp"
	do shell script "printf '%s\\n%s\\n%s\\n' " & quoted form of nonce & " " & quoted form of outcome & " " & quoted form of detail & " > " & quoted form of tmp & " && mv " & quoted form of tmp & " " & quoted form of (dir & "result")
end run
