"""Ad platform API addresses. Both platforms switch old versions off, so check these yearly.

Google Ads v26 stops working in November 2027:
  https://developers.google.com/google-ads/api/docs/sunset-dates
Meta v27.0 (November 2026) had no end date yet in December 2026. Versions last about a year:
  https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog
"""

from __future__ import annotations

GOOGLE_ADS_BASE = "https://googleads.googleapis.com/v26"
META_GRAPH_BASE = "https://graph.facebook.com/v27.0"
