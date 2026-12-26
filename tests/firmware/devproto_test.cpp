// Host test for devproto.h: g++ -std=c++17 -Wall -Wextra -I<folder holding ArduinoJson.h> -I../../firmware/JazAI_Companion devproto_test.cpp
#include <cstdio>
#include <cstdlib>
#include <string>
#include "devproto.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

static const char *parse(const char *json, int &slot, NetProfile &p) {
  JsonDocument d;
  if (deserializeJson(d, json)) return "json";
  return devParseNetSet(d.as<JsonObjectConst>(), slot, p, 3920);
}

int main() {
  // discovery answers
  uint16_t port = 0;
  const char *ok = "JAZAI-HERE 1 3920";
  CHECK(parseDiscoveryReply(ok, strlen(ok), port) && port == 3920);
  const char *bad[] = {"JAZAI-HERE 1 80", "JAZAI-HERE 1 99999", "JAZAI-HERE 1 ", "XJAZAI-HERE 1 3920", "JAZAI-HERE 1 39a0",
                       "JAZAI-HERE 2 3920", "JAZAI-HERE 1 392000", "", "JAZAI-DISCOVER 1", "JAZAI-HERE 1 3920\n"};
  for (const char *b : bad) { port = 0; CHECK(!parseDiscoveryReply(b, strlen(b), port) && port == 0); }
  CHECK(strlen(DISCOVER_REQUEST) < 32);

  // command names
  CHECK(devLookup("hello") == DC_HELLO);
  CHECK(devLookup("check") == DC_CHECK);
  CHECK(devLookup("factory_reset") == DC_FACTORY);
  CHECK(devLookup("forget_pairing") == DC_FORGET);
  CHECK(devLookup("nope") == DC_NONE && devLookup("") == DC_NONE && devLookup(nullptr) == DC_NONE);
  CHECK(devLookup("HELLO") == DC_NONE);
  for (size_t i = 0; i < DEV_COMMAND_COUNT; i++) {
    CHECK(devLookup(DEV_COMMANDS[i].name) == DEV_COMMANDS[i].cmd);
    for (size_t j = i + 1; j < DEV_COMMAND_COUNT; j++) CHECK(strcmp(DEV_COMMANDS[i].name, DEV_COMMANDS[j].name) != 0);
  }

  // reading lines
  {
    DevLine l;
    std::string got;
    int lines = 0;
    const char *text = "{\"cmd\":\"a\"}\r\n\n{\"cmd\":\"b\"}\n{\"cm";
    for (const char *c = text; *c; c++) if (l.feed(*c)) { lines++; got += l.buf; got += "|"; }
    CHECK(lines == 2);
    CHECK(got == "{\"cmd\":\"a\"}|{\"cmd\":\"b\"}|");
    CHECK(!l.feed('d') && !l.feed('"'));
    CHECK(l.feed('\n') && std::string(l.buf) == "{\"cmd\"");
    // a line that is too long is dropped whole, then the next one works
    std::string longLine(DEV_LINE_MAX + 50, 'x');
    bool any = false;
    for (char c : longLine) any |= l.feed(c);
    CHECK(!any);
    CHECK(!l.feed('\n'));
    CHECK(l.overflow);
    l.overflow = false;
    for (const char *c = "{\"cmd\":\"ok\"}"; *c; c++) CHECK(!l.feed(*c));
    CHECK(l.feed('\n') && std::string(l.buf) == "{\"cmd\":\"ok\"}");
    // exactly the longest allowed line still passes
    std::string edge(DEV_LINE_MAX - 1, 'y');
    bool done = false;
    for (char c : edge) done |= l.feed(c);
    CHECK(!done && l.feed('\n') && strlen(l.buf) == (size_t)DEV_LINE_MAX - 1);
  }

  // saving a network from the PC
  int slot = -1;
  NetProfile p;
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"MyWifi\",\"pass\":\"secret123\"}", slot, p) == nullptr);
  CHECK(slot == 0 && p.used && p.kind == NET_HOME && !strcmp(p.host, "auto") && p.port == 3920 && !p.tls);
  CHECK(!strcmp(p.ssid, "MyWifi") && !strcmp(p.pass, "secret123"));
  CHECK(parse("{\"slot\":1,\"kind\":1,\"ssid\":\"Hot\",\"pass\":\"password1\"}", slot, p) == nullptr && !strcmp(p.host, "192.168.137.1"));
  CHECK(parse("{\"slot\":2,\"kind\":\"phone\",\"ssid\":\"Phone\",\"pass\":\"password1\",\"host\":\"pc.tail1.ts.net\"}", slot, p) == nullptr);
  CHECK(p.tls && p.port == 443 && !strcmp(p.host, "pc.tail1.ts.net"));
  CHECK(parse("{\"slot\":2,\"kind\":\"phone\",\"ssid\":\"Phone\",\"pass\":\"password1\"}", slot, p) != nullptr);          // a phone needs the tunnel address
  CHECK(parse("{\"slot\":3,\"kind\":\"board\",\"ssid\":\"JazAI-Direct\",\"pass\":\"12345678\"}", slot, p) == nullptr && !strcmp(p.host, "192.168.4.2"));
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Open\"}", slot, p) == nullptr && !p.pass[0]);                        // open network
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Net\",\"host\":\"192.168.1.20\",\"port\":4000}", slot, p) == nullptr && p.port == 4000);
  CHECK(!strcmp(parse("{\"slot\":4,\"kind\":\"home\",\"ssid\":\"x\"}", slot, p), "slot must be 0 to 3"));
  CHECK(!strcmp(parse("{\"kind\":\"home\",\"ssid\":\"x\"}", slot, p), "slot must be 0 to 3"));
  CHECK(!strcmp(parse("{\"slot\":0,\"kind\":\"wifi\",\"ssid\":\"x\"}", slot, p), "unknown kind"));
  CHECK(!strcmp(parse("{\"slot\":0,\"kind\":9,\"ssid\":\"x\"}", slot, p), "unknown kind"));
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"01234567890123456789012345678901234\"}", slot, p) != nullptr);        // 35 characters
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Net\",\"pass\":\"short\"}", slot, p) != nullptr);                     // 5 characters
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Net\",\"port\":80}", slot, p) != nullptr);                            // below 1024
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Net\",\"port\":70000}", slot, p) != nullptr);
  CHECK(parse("{\"slot\":0,\"kind\":\"home\"}", slot, p) != nullptr);                                                        // no Wi-Fi name
  CHECK(parse("{\"slot\":0,\"kind\":\"home\",\"ssid\":\"Net\",\"host\":\"bad host!\"}", slot, p) != nullptr);

  CHECK(!strcmp(devResetName(3), "software restart") && !strcmp(devResetName(9), "brownout (power dipped)"));
  CHECK(!strcmp(devResetName(99), "unknown"));

  if (failures) { printf("%d failures\n", failures); return 1; }
  printf("OK\n");
  return 0;
}
