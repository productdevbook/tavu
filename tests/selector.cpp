#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <random>
#include <vector>

enum class PageType { kTab, kOther };
struct PageNode {
  enum class LoadingState { kLoadedIdle, kLoading };
  int last_change_time;
  bool visible = false, protected_tab = false, loaded = true;
  bool tab = true, has_frame = true;
  bool already_discarded = false, has_state = true;
  mutable bool checked = false;
  PageType GetType() const { return tab ? PageType::kTab : PageType::kOther; }
  bool IsVisible() const { return visible; }
  LoadingState GetLoadingState() const {
    return loaded ? LoadingState::kLoadedIdle : LoadingState::kLoading;
  }
  bool GetPrimaryMainFrameNode() const { return has_frame; }
#if defined(TAVU_CHROMIUM_159)
  int GetLastVisibilityChangeTime() const { return last_change_time; }
#else
  const PageNode& GetVisibilityState() const { return *this; }
#endif
};
struct PageLiveStateDecorator {
  struct Data {
    bool discarded;
    static const Data* FromPageNode(const PageNode* page) {
      static constexpr Data states[] = {{false}, {true}};
      return page->has_state ? &states[page->already_discarded] : nullptr;
    }
    bool IsDiscarded() const { return discarded; }
  };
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
    assert(!page->checked && !page->already_discarded);
    page->checked = true;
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

// Independent reference for the original selection rule, including ties.
Pages Reference(const Pages& pages) {
  Pages eligible;
  size_t idle = 0;
  for (const auto* page : pages) {
    if (!page->tab || page->visible || !page->loaded || !page->has_frame ||
        page->already_discarded)
      continue;
    ++idle;
    if (!page->protected_tab)
      eligible.push_back(page);
  }
  std::stable_sort(eligible.begin(), eligible.end(), [](auto a, auto b) {
    return a->last_change_time < b->last_change_time;
  });
  eligible.resize(std::min<size_t>({4, eligible.size(), idle > 6 ? idle - 6 : 0}));
  return eligible;
}

size_t Verify(MemorySaverModePolicy& policy) {
  auto* eligibility = DiscardEligibilityPolicy::GetFromGraph(&policy.graph);
  eligibility->checks = 0;
  for (const auto* page : policy.graph.pages)
    page->checked = false;
  discarded.clear();
  policy.TrimBackgroundTabs();
  assert(discarded == Reference(policy.graph.pages));
  for (const auto* page : discarded)
    assert(page->checked);
  return eligibility->checks;
}

int main() {
  MemorySaverModePolicy policy;
  std::vector<PageNode> storage(1000);
  for (int i = 0; i < 1000; ++i) {
    storage[i].last_change_time = i;
    policy.graph.pages.insert(policy.graph.pages.begin(), &storage[i]);
    storage[0].visible = true;
    storage[1].loaded = false;
    storage[2].protected_tab = true;
    Verify(policy);
    assert(discarded.size() == size_t(std::clamp(i - 7, 0, 4)));
    for (size_t j = 0; j < discarded.size(); ++j)
      assert(discarded[j] == &storage[3 + j]);
  }

  // A discarded tab can retain its main frame and loaded state. Repeated
  // scans must stop at six remaining tabs, even if renderers stay alive.
  policy.graph.pages.clear();
  for (int i = 0; i < 12; ++i) {
    storage[i] = PageNode{i};
    policy.graph.pages.push_back(&storage[i]);
  }
  for (size_t expected : {4u, 2u, 0u, 0u}) {
    Verify(policy);
    assert(discarded.size() == expected);
    for (const auto* page : discarded)
      storage[page->last_change_time].already_discarded = true;
  }

  std::mt19937 rand(2026);
  for (int iteration = 0; iteration < 1000; ++iteration) {
    policy.graph.pages.clear();
    const size_t count = iteration < 500 ? storage.size() : rand() % 50;
    for (size_t i = 0; i < count; ++i) {
      auto& page = storage[i];
      page.last_change_time = rand() % 30;
      page.visible = rand() % 5 == 0;
      page.loaded = rand() % 3 != 0;
      page.protected_tab = rand() % 4 == 0;
      page.tab = rand() % 7 != 0;
      page.has_frame = rand() % 9 != 0;
      page.has_state = rand() % 5 != 0;
      page.already_discarded = page.has_state && rand() % 4 == 0;
      policy.graph.pages.push_back(&page);
    }
    Verify(policy);
  }

  policy.graph.pages.clear();
  for (size_t i = 0; i < storage.size(); ++i) {
    storage[i] = PageNode{static_cast<int>(i)};
    policy.graph.pages.push_back(&storage[i]);
    if (i < 10)
      assert(Verify(policy) == (i < 6 ? 0 : i - 5));
  }
  assert(Verify(policy) == 4);
  std::reverse(policy.graph.pages.begin(), policy.graph.pages.end());
  assert(Verify(policy) == 4);
  std::shuffle(policy.graph.pages.begin(), policy.graph.pages.end(), rand);
  assert(Verify(policy) == 4);

  // Protected pages occupy all four initial slots. Tied replacements must
  // follow graph order, including when every remaining page is protected.
  policy.graph.pages.clear();
  for (auto& page : storage) {
    page.last_change_time = 0;
    page.protected_tab = true;
    policy.graph.pages.push_back(&page);
  }
  assert(Verify(policy) == storage.size());
  for (size_t i = 4; i < 8; ++i)
    storage[i].protected_tab = false;
  assert(Verify(policy) == 8);
}
