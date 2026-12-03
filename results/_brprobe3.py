import sys
sys.path.insert(0,'scripts')
import etf_book_band_ruler as B
print("rc explicit:", B.check(panel_bar="2026-12-01"))
print("rc auto:", B.check())
import inspect
src=inspect.getsource(B.check)
print("has gate:", "core48 panel is on" in src)
