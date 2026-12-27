#include <algorithm>
#include <array>
#include <random>
#include <cassert>
#include <cstddef>
#include <vector>

enum class PageType { kTab };
struct PageNode {
  enum class LoadingState { kLoadedIdle, kLoading };
  int last_change_time;
  bool visible = false, protected_tab = false, loaded = true;
  PageType GetType() const { return PageType::kTab; }
  bool IsVisible() const { return visible; }
  LoadingState GetLoadingState() const {
    return loaded ? LoadingState::kLoadedIdle : LoadingState::kLoading;
  }
  bool GetPrimaryMainFrameNode() const { return true; }
  const PageNode& GetVisibilityState() const { return *this; }
};
using Pages = std::vector<const PageNode*>;
struct Graph {
  Pages pages;
  const Pages& GetAllPageNodes() { return pages; }
};
enum class CanDiscardResult { kEligible, kProtected };
struct DiscardEligibilityPolicy {
  enum class DiscardReason { PROACTIVE };
  static auto GetFromGraph(Graph*) {
    static DiscardEligibilityPolicy policy;
    return &policy;
  }
  size_t checks = 0;
  CanDiscardResult CanDiscard(const PageNode* page, DiscardReason) {
    ++checks;
    return page->protected_tab ? CanDiscardResult::kProtected :
                                 CanDiscardResult::kEligible;
  }
};
Pages discarded;
struct PageDiscardingHelper {
  static auto GetFromGraph(Graph*) {
    static PageDiscardingHelper helper;
    return &helper;
  }
  void ImmediatelyDiscardMultiplePages(Pages pages,
      DiscardEligibilityPolicy::DiscardReason, bool ignore_recent) {
    assert(!ignore_recent);
    discarded = pages;
  }
};
struct MemorySaverModePolicy {
  Graph graph;
  Graph* GetOwningGraph() { return &graph; }
  void TrimBackgroundTabs();
};
// METHOD
int main() {
  MemorySaverModePolicy policy;
  std::vector<PageNode> storage(1000);
  for (int i = 0; i < 1000; ++i) {
    storage[i].last_change_time = i;
    policy.graph.pages.insert(policy.graph.pages.begin(), &storage[i]);
    storage[0].visible = true;
    storage[1].loaded = false;
    storage[2].protected_tab = true;
    discarded.clear();
    policy.TrimBackgroundTabs();
    assert(discarded.size() == size_t(std::clamp(i - 7, 0, 4)));
    for (size_t j = 0; j < discarded.size(); ++j)
      assert(discarded[j] == &storage[3 + j]);
  }

  auto* eligibility = DiscardEligibilityPolicy::GetFromGraph(&policy.graph);
  std::mt19937 rand(2026);
  for (int iteration = 0; iteration < 500; ++iteration) {
    policy.graph.pages.clear();
    Pages expected;
    size_t idle = 0;
    for (auto& page : storage) {
      page.last_change_time = rand() % 30;
      page.visible = rand() % 5 == 0;
      page.loaded = rand() % 3 != 0;
      page.protected_tab = rand() % 4 == 0;
      policy.graph.pages.push_back(&page);
      if (page.visible || !page.loaded) continue;
      ++idle;
      if (!page.protected_tab) expected.push_back(&page);
    }
    std::stable_sort(expected.begin(), expected.end(), [](auto a, auto b) {
      return a->last_change_time < b->last_change_time;
    });
    expected.resize(std::min<size_t>({4, expected.size(), idle > 6 ? idle - 6 : 0}));
    discarded.clear();
    policy.TrimBackgroundTabs();
    assert(discarded == expected);
  }
  policy.graph.pages.clear();
  eligibility->checks = 0;
  for (size_t i = 0; i < storage.size(); ++i) {
    storage[i] = PageNode{static_cast<int>(i)};
    policy.graph.pages.push_back(&storage[i]);
    if (i == 5) {
      policy.TrimBackgroundTabs();
      assert(eligibility->checks == 0);
    }
  }
  policy.TrimBackgroundTabs();
  assert(eligibility->checks == 4);
}
