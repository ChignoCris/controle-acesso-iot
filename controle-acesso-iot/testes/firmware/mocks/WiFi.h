#pragma once
#include "Arduino.h"
#define WL_CONNECTED 3
struct WiFiMock { void begin(const char*, const char*, int) {} int status() { return WL_CONNECTED; } int RSSI() { return -55; } };
extern WiFiMock WiFi;
class WiFiClient {};
