# Public research
Optional Firecrawl Cloud extraction for approved public sources. Dry run with `python tools/research/firecrawl_public.py URL --allowed-host HOST`. Add `--execute` and set `FIRECRAWL_API_KEY` in the environment to send the URL to Firecrawl. Check source terms and cost first. Never submit private documents or use extracted text as an automatic scoring input.

For public page change monitoring, set CHANGEDETECTION_IMAGE to a reviewed
official image version or digest and run
`docker compose -f tools/research/compose.changedetection.yml up`.
The UI binds to localhost. Review site terms and polling limits. Keep alerts
outside scoring and verify any changes against the original source.
