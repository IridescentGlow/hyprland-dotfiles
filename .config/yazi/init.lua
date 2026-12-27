-- Japanese mode (hypr/jp/jp.sh, SUPER+ALT+J): a heading in front of the path,
-- and the mode's name at the bottom left. Read when yazi starts.
local state = os.getenv("XDG_STATE_HOME") or (os.getenv("HOME") .. "/.local/state")
local mark = io.open(state .. "/jp-mode")
if mark then
	mark:close()
	Header:children_add(function() return ui.Span("書庫  "):bold() end, 500, Header.LEFT)

	local modes = { NOR = "通常", SEL = "選択", UNS = "解除" }
	local mode = Status.mode
	function Status:mode()
		local name = modes[tostring(self._tab.mode):sub(1, 3):upper()]
		if not name then return mode(self) end
		local style = self:style()
		return ui.Line {
			ui.Span(th.status.sep_left.open):fg(style.main:bg()):bg(App.bg()),
			ui.Span(" " .. name .. " "):style(style.main),
			ui.Span(th.status.sep_left.close):fg(style.main:bg()):bg(style.alt:bg()),
		}
	end
end
