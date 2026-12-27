// Linux helpers. No shell is used and input files are never executed by scan.
#include <algorithm>
#include <array>
#include <charconv>
#include <cerrno>
#include <cstring>
#include <iostream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unistd.h>

using View = std::string_view;
using U = unsigned long long;
// objdump emits ASCII separators. Keep the token boundaries independent of locale.
static bool space(char c) { return c == ' ' || (c >= '\t' && c <= '\r'); }

static View trim(View s) {
  while (!s.empty() && space(s.front()))
    s.remove_prefix(1);
  while (!s.empty() && space(s.back()))
    s.remove_suffix(1);
  return s;
}

static View word(View s) {
  size_t n = 0;
  while (n < s.size() && !space(s[n]))
    ++n;
  return s.substr(0, n);
}

// Most lines fit in one input block. Copy only those crossing a boundary.
class RangeLines {
  int fd = STDIN_FILENO, second;
  std::array<char, 65536> block;
  size_t pos = 0, end = 0;
  std::string partial;

public:
  bool failed = false;
  explicit RangeLines(int next) : second(next) {}

  bool next(View &line) {
    partial.clear();
    for (;;) {
      if (pos == end) {
        ssize_t count;
        do {
          count = read(fd, block.data(), block.size());
        } while (count < 0 && errno == EINTR);
        if (count < 0) {
          failed = true;
          return false;
        }
        if (!count) {
          if (fd == second) {
            line = partial;
            return !line.empty();
          }
          fd = second;
          if (!partial.empty()) {
            line = partial;
            return true;
          }
          continue;
        }
        end = static_cast<size_t>(count);
        pos = 0;
      }
      const char *begin = block.data() + pos;
      auto newline = static_cast<const char *>(std::memchr(begin, '\n', end - pos));
      if (!newline) {
        partial.append(begin, end - pos);
        pos = end;
        continue;
      }
      line = View(begin, newline - begin);
      pos += line.size() + 1;
      if (!partial.empty()) {
        partial.append(line);
        line = partial;
      }
      return true;
    }
  }
};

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
  RangeLines ranges(next_fd);
  View s;
  auto next = [&] {
    if (next_fd >= 0)
      return ranges.next(s);
    if (!std::getline(std::cin, line))
      return false;
    s = line;
    return true;
  };
  while (next()) {
    auto colon = s.find(':');
    if (colon == View::npos)
      continue;
    if (s.front() != ' ') {
      previous.clear();
      continue;
    }
    auto address = [&] { return trim(s.substr(0, colon)); };
    View rest = trim(s.substr(colon + 1));
    View op = word(rest);
    if (op.empty() || op == "...")
      continue;
    auto operands = [&] { return trim(rest.substr(op.size())); };
    ++counts[0];
    if (!previous.empty() && address() == previous)
      ++counts[1];
    previous.clear();
    if (starts(op, "nop")) {
      ++counts[2];
      continue;
    }
    if (op == "mov") {
      counts[3] += same_reg(operands(), arm);
      continue;
    }
    if (arm ? (op == "bl" || op == "blr") : (op == "call" || op == "callq")) {
      ++counts[4];
      View arg = operands();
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
      if (!hex_number(address(), pc))
        return 3;
      ++costs[found->second];
      recent[cursor++ % recent.size()] = {pc, found->second};
      continue;
    }
    bool branch =
        arm ? (op == "b" || starts(op, "b.") || starts(op, "tbz") ||
               starts(op, "tbnz") || starts(op, "cbz") || starts(op, "cbnz"))
            : op[0] == 'j';
    if (!branch)
      continue;
    View arg = operands();
    if (arg.empty())
      continue;
    ++counts[5];
    if (arm && arg.rfind(',') != View::npos)
      arg = trim(arg.substr(arg.rfind(',') + 1));
    auto token = word(arg);
    if (starts(token, "0x"))
      token.remove_prefix(2);
    U dest, pc;
    if (!hex_number(token, dest))
      continue;
    if (!hex_number(address(), pc))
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
  if (ranges.failed || std::cin.bad() || !counts[0])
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
