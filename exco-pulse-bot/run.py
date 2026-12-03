"""Weekly job: download workbook -> render full dashboard PNG -> upload to SharePoint.
The existing Power Automate flow then attaches that pulse.png and sends it.
"""
import datetime, subprocess, sys
import graph
from build_html import build_html

XLSM_PATH = "Action Tracker - Exco/Executive Action Tracker/Exco_Action_Tracker.xlsm"
PNG_PATH  = "Action Tracker - Exco/Executive Action Tracker/pulse.png"

def workbook_asat(path):
    """As-At Rule: report every figure as at the workbook's own last-saved date,
    not the render date. If the workbook has not been updated, the dashboard then
    honestly shows its true vintage instead of silently looking current."""
    try:
        import openpyxl
        props = openpyxl.load_workbook(path, read_only=True).properties
        d = props.modified or props.created
        if d:
            return d.date()
    except Exception as e:
        print("could not read workbook save date, falling back to today:", e)
    return datetime.date.today()

def main():
    # An explicit YYYY-MM-DD argument still overrides (used for back-testing).
    override = datetime.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else None

    token = graph.get_token()
    graph.download(XLSM_PATH, "tracker.xlsm", token)

    report_date = override or workbook_asat("tracker.xlsm")

    html, data = build_html("tracker.xlsm", report_date)
    open("fresh.html", "w", encoding="utf-8").write(html)
    print("report_date:", report_date.isoformat(), "(workbook as-at)", "waffle:", data["waffle"])

    subprocess.run(["node", "render.js"], check=True)

    graph.upload("pulse.png", PNG_PATH, token)
    print("done - pulse.png published to SharePoint")

if __name__ == "__main__":
    main()
