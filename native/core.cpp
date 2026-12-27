// Linux helpers. No shell is used and input files are never executed by scan.
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdio>
#include <iostream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unistd.h>

using View = std::string_view;
using U = unsigned long long;
constexpr View space = " \t\r\n\v\f";

static View trim(View s) {
  auto first = s.find_first_not_of(space);
  if (first == View::npos)
    return {};
  return s.substr(first, s.find_last_not_of(space) - first + 1);
}
static bool starts(View s, View p) { return s.substr(0, p.size()) == p; }

static bool hex_number(View s, U &value) {
  if (s.empty())
    return false;
  auto parsed = std::from_chars(s.data(), s.data() + s.size(), value, 16);
  return parsed.ec == std::errc{} && parsed.ptr == s.data() + s.size();
}

static bool same_reg(View args, bool arm) {
  auto comma = args.find(',');
  if (comma == View::npos)
    return false;
  auto reg = args.substr(0, comma);
  auto src = args.substr(comma + 1);
  if (reg.empty() || reg != (arm ? trim(src) : src))
    return false;
  if (arm) {
    if (reg[0] != 'x' || reg.size() < 2 || reg.size() > 3)
      return false;
    int n = 0;
    auto p = std::from_chars(reg.data() + 1, reg.data() + reg.size(), n);
    return p.ec == std::errc{} && p.ptr == reg.data() + reg.size() && n >= 0 &&
           n <= 30 && (reg.size() == 2 || reg[1] != '0');
  }
  constexpr View regs[] = {"rax", "rbx", "rcx", "rdx", "rsp", "rbp",
                           "rdi", "rsi", "r8",  "r9",  "r10", "r11",
                           "r12", "r13", "r14", "r15"};
  return std::find(std::begin(regs), std::end(regs), reg) != std::end(regs);
}

template <size_t N>
static void object(const std::array<View, N> &keys,
                   const std::array<U, N> &data) {
  std::cout << '{';
  bool first = true;
  for (size_t i = 0; i < N; ++i) {
    if (!data[i])
      continue;
    if (!first)
      std::cout << ',';
    first = false;
    std::cout << '"' << keys[i] << "\":" << data[i];
  }
  std::cout << '}';
}

static int scan(bool arm, int argc, char **argv, int next_fd) {
  constexpr std::array<View, 5> groups = {"allocate", "release", "copy", "io",
                                          "sync"};
  constexpr std::array<View, 7> stats = {
      "instructions", "jump_to_next", "nop_sites", "same_register_moves",
      "calls",        "branches",     "back_edges"};
  std::unordered_map<View, size_t> labels;
  for (int i = next_fd < 0 ? 3 : 4; i < argc; ++i) {
    View pair = argv[i];
    auto pos = pair.find('=');
    auto group = std::find(groups.begin(), groups.end(), pair.substr(0, pos));
    if (pos == View::npos || group == groups.end())
      return 2;
    labels.emplace(pair.substr(pos + 1), group - groups.begin());
  }
  std::array<U, 7> counts{};
  std::array<U, 5> costs{}, loops{};
  struct Call {
    U address;
    size_t type;
  };
  std::array<Call, 128> recent{};
  size_t cursor = 0;
  std::string line, previous;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  for (;;) {
    if (!std::getline(std::cin, line)) {
      if (std::cin.bad() || !std::cin.eof())
        return 3;
      if (next_fd < 0)
        break;
      // Both inputs end at line boundaries. Keep the recent calls and all
      // counters alive while switching to the verified second range.
      if (dup2(next_fd, STDIN_FILENO) < 0)
        return 3;
      close(next_fd);
      next_fd = -1;
      std::clearerr(stdin);
      std::cin.clear();
      continue;
    }
    View s = line;
    auto colon = s.find(':');
    if (colon == View::npos)
      continue;
    if (s.front() != ' ') {
      previous.clear();
      continue;
    }
    View address = trim(s.substr(0, colon)), rest = trim(s.substr(colon + 1));
    auto end = rest.find_first_of(space);
    View op = rest.substr(0, end);
    if (op.empty() || op == "...")
      continue;
    auto arg = end == View::npos ? View{} : trim(rest.substr(end));
    ++counts[0];
    if (!previous.empty() && address == previous)
      ++counts[1];
    previous.clear();
    if (starts(op, "nop")) {
      ++counts[2];
      continue;
    }
    if (op == "mov") {
      counts[3] += same_reg(arg, arm);
      continue;
    }
    if (arm ? (op == "bl" || op == "blr") : (op == "call" || op == "callq")) {
      ++counts[4];
      auto left = arg.find('<');
      if (left == View::npos)
        continue;
      auto label = arg.substr(left + 1);
      label = label.substr(0, label.find('>'));
      if (label.find_first_of("+-") != View::npos)
        continue;
      auto found = labels.find(label.substr(0, label.find('@')));
      if (found == labels.end())
        continue;
      U pc;
      if (!hex_number(address, pc))
        return 3;
      ++costs[found->second];
      recent[cursor++ % recent.size()] = {pc, found->second};
      continue;
    }
    bool branch =
        arm ? (op == "b" || starts(op, "b.") || starts(op, "tbz") ||
               starts(op, "tbnz") || starts(op, "cbz") || starts(op, "cbnz"))
            : op[0] == 'j';
    if (!branch || arg.empty())
      continue;
    ++counts[5];
    if (arm && arg.rfind(',') != View::npos)
      arg = trim(arg.substr(arg.rfind(',') + 1));
    auto token = arg.substr(0, arg.find_first_of(space));
    if (starts(token, "0x"))
      token.remove_prefix(2);
    U dest, pc;
    if (!hex_number(token, dest))
      continue;
    if (!hex_number(address, pc))
      return 3;
    if (op == "jmp" || op == "b")
      previous = token;
    if (dest >= pc)
      continue;
    ++counts[6];
    if (pc - dest > 512)
      continue;
    unsigned seen = 0;
    for (size_t j = 0; j < std::min(cursor, recent.size()); ++j) {
      auto item = recent[(cursor - 1 - j) % recent.size()];
      if (item.address < dest)
        break;
      seen |= 1U << item.type;
    }
    for (size_t k = 0; k < loops.size(); ++k)
      loops[k] += (seen >> k) & 1U;
  }
  if (!counts[0])
    return 3;
  std::cout << "{\"static_counts\":";
  object(stats, counts);
  std::cout << ",\"named_call_sites\":";
  object(groups, costs);
  std::cout << ",\"short_backward_edges_with_calls\":";
  object(groups, loops);
  std::cout << "}\n";
  return 0;
}

int main(int argc, char **argv) {
  if (argc < 3)
    return 2;
  int next_fd = -1;
  if (View(argv[1]) == "scan-pair" && argc >= 4) {
    View value = argv[3];
    auto end = value.data() + value.size();
    auto parsed = std::from_chars(value.data(), end, next_fd);
    if (parsed.ec != std::errc{} || parsed.ptr != end || next_fd < 3)
      return 2;
  } else if (View(argv[1]) != "scan") {
    return 2;
  }
  return scan(View(argv[2]) == "aarch64", argc, argv, next_fd);
}
