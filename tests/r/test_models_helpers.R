# tests/r/test_models_helpers.R — run: Rscript tests/r/test_models_helpers.R <repo-root>
repo_root <- commandArgs(trailingOnly = TRUE)[[1]]
eval(parse(file.path(repo_root, "templates", "models-helpers.R.txt")))  # test harness only; manuscripts paste
expect_error_matching <- function(expr, pattern) {
  message_seen <- tryCatch({ expr; NULL }, error = function(e) conditionMessage(e))
  if (is.null(message_seen) || !grepl(pattern, message_seen)) stop("expected error /", pattern, "/, got: ", message_seen)
}
design <- list(models = list(
  M1 = list(baseline = list("2023-08/2024-09"), post = list("2024-10/2025-09")),
  M9 = list(baseline = list("2024-07"), post = list("2024-10/2025-09"))))
month_dates <- seq(as.Date("2023-08-01"), as.Date("2024-09-01"), by = "month")
stopifnot("window text" = rc_window(month_dates, "%Y-%m") == "2023-08/2024-09",
          "one-month window" = rc_window(as.Date("2024-07-15"), "%Y-%m") == "2024-07",
          "matching windows pass" = isTRUE(rc_assert_windows("M1", rc_window(month_dates, "%Y-%m"), "2024-10/2025-09")),
          "order of windows does not matter" = isTRUE(rc_assert_windows("M1", "2023-08/2024-09", c("2024-10/2025-09"))))
expect_error_matching(rc_assert_windows("M9", "2023-08/2024-09", "2024-10/2025-09"), "model M9 uses baseline window \\[2023-08/2024-09\\] but the design block declares \\[2024-07\\]")
expect_error_matching(rc_assert_windows("M1", "2023-08/2024-09", "2024-11/2025-09"), "post window")
expect_error_matching(rc_assert_windows("M7", "x", "y"), "no model 'M7'")
expect_error_matching(rc_window(as.Date(NA)), "empty")
stopifnot("numeric (year) windows" = rc_window(c(2011, 2013, 2015)) == "2011/2015")
cat("models-helpers: OK\n")
