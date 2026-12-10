"""Reference data: the 30 busiest US airports (scope of FlightRisk) and airline names."""

AIRPORTS: dict[str, tuple[str, str, float, float]] = {
    # code: (name, city, lat, lon)
    "ATL": ("Hartsfield-Jackson Atlanta International", "Atlanta, GA", 33.6407, -84.4277),
    "DFW": ("Dallas/Fort Worth International", "Dallas, TX", 32.8998, -97.0403),
    "DEN": ("Denver International", "Denver, CO", 39.8561, -104.6737),
    "ORD": ("Chicago O'Hare International", "Chicago, IL", 41.9742, -87.9073),
    "LAX": ("Los Angeles International", "Los Angeles, CA", 33.9416, -118.4085),
    "CLT": ("Charlotte Douglas International", "Charlotte, NC", 35.2144, -80.9473),
    "LAS": ("Harry Reid International", "Las Vegas, NV", 36.0840, -115.1537),
    "PHX": ("Phoenix Sky Harbor International", "Phoenix, AZ", 33.4352, -112.0101),
    "MCO": ("Orlando International", "Orlando, FL", 28.4312, -81.3081),
    "SEA": ("Seattle-Tacoma International", "Seattle, WA", 47.4502, -122.3088),
    "MIA": ("Miami International", "Miami, FL", 25.7959, -80.2870),
    "IAH": ("George Bush Intercontinental", "Houston, TX", 29.9902, -95.3368),
    "JFK": ("John F. Kennedy International", "New York, NY", 40.6413, -73.7781),
    "EWR": ("Newark Liberty International", "Newark, NJ", 40.6895, -74.1745),
    "SFO": ("San Francisco International", "San Francisco, CA", 37.6213, -122.3790),
    "FLL": ("Fort Lauderdale-Hollywood International", "Fort Lauderdale, FL", 26.0742, -80.1506),
    "MSP": ("Minneapolis-St Paul International", "Minneapolis, MN", 44.8848, -93.2223),
    "LGA": ("LaGuardia", "New York, NY", 40.7769, -73.8740),
    "DTW": ("Detroit Metropolitan Wayne County", "Detroit, MI", 42.2162, -83.3554),
    "BOS": ("Boston Logan International", "Boston, MA", 42.3656, -71.0096),
    "PHL": ("Philadelphia International", "Philadelphia, PA", 39.8744, -75.2424),
    "SLC": ("Salt Lake City International", "Salt Lake City, UT", 40.7899, -111.9791),
    "BWI": ("Baltimore/Washington International", "Baltimore, MD", 39.1774, -76.6684),
    "DCA": ("Ronald Reagan Washington National", "Arlington, VA", 38.8512, -77.0402),
    "SAN": ("San Diego International", "San Diego, CA", 32.7338, -117.1933),
    "IAD": ("Washington Dulles International", "Dulles, VA", 38.9531, -77.4565),
    "TPA": ("Tampa International", "Tampa, FL", 27.9772, -82.5311),
    "BNA": ("Nashville International", "Nashville, TN", 36.1263, -86.6774),
    "AUS": ("Austin-Bergstrom International", "Austin, TX", 30.1975, -97.6664),
    "MDW": ("Chicago Midway International", "Chicago, IL", 41.7868, -87.7522),
}

AIRLINES: dict[str, str] = {
    "AA": "American", "DL": "Delta", "UA": "United", "WN": "Southwest", "B6": "JetBlue",
    "AS": "Alaska", "NK": "Spirit", "F9": "Frontier", "G4": "Allegiant", "HA": "Hawaiian",
    "SY": "Sun Country", "MQ": "Envoy (American Eagle)", "OO": "SkyWest", "YX": "Republic",
    "9E": "Endeavor (Delta Connection)", "OH": "PSA (American Eagle)", "QX": "Horizon", "ZW": "Air Wisconsin",
}

TIME_BLOCKS = ["morning", "midday", "evening", "night"]  # 05-10, 11-15, 16-20, 21-04


def time_block(hour: int) -> str:
    if 5 <= hour <= 10:
        return "morning"
    if 11 <= hour <= 15:
        return "midday"
    if 16 <= hour <= 20:
        return "evening"
    return "night"
