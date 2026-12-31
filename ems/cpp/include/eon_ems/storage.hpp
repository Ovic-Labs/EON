#pragma once
#include "ems.hpp"
#include <algorithm>
#include <stdexcept>

namespace eon::ems::storage {
using Text = std::optional<std::string>;
enum class Deletion { REQUESTED, SCHEDULED, EXECUTING, COMPLETED, FAILED };
enum class Write { STORED, DUPLICATE };
struct Failure { std::string code; };
template<class T> using Outcome = std::variant<T, Failure>;
struct Receipt {
  Write status;
  std::string event_id;
  Text memory_id;
  Disposition disposition;
};
struct Page { std::vector<Event> events; Text next_cursor; };
struct Query {
  int limit{25};
  Text cursor, start, end;
  template<class F> void fields(F visit) const {
    if (limit < 1 || limit > 100 || (cursor && cursor->size()!=60))
      throw std::invalid_argument("INVALID_REQUEST");
    visit("version",std::string{"1"});
    visit("op",std::string{"list"});
    visit("limit",limit);
    visit("cursor",cursor);
    visit("start",start);
    visit("end",end);
  }
};
struct Delivery {
  std::string response_b64;
  Context context;
  std::string ers_version;
  template<class F> void fields(F visit) const {
    if (response_b64.empty() || response_b64.size()>5592408 || ers_version.empty())
      throw std::invalid_argument("INVALID_REQUEST");
    visit("version",std::string{"1"});
    visit("op",std::string{"ingest"});
    visit("response_b64",response_b64);
    visit("context",context);
    visit("ers_version",ers_version);
  }
};
enum class Action { get, request_deletion, status, execute };
template<Action A> struct Reference {
  std::string id;
  template<class F> void fields(F visit) const {
    if (id.size()!=32 || id.find_first_not_of("0123456789abcdef")!=std::string::npos)
      throw std::invalid_argument("INVALID_REQUEST");
    visit("version",std::string{"1"});
    visit("op",std::string{A==Action::get?"get":A==Action::request_deletion?"delete":A==Action::status?"status":"execute"});
    visit("id",id);
  }
};
// A trusted host owns authentication and transport. No database key crosses this API.
class Client {
public:
  virtual ~Client()=default;
  virtual Outcome<Receipt> ingest(const Delivery&)=0;
  virtual Outcome<Page> list(const Query&)=0;
  virtual Outcome<Event> get(const Reference<Action::get>&)=0;
  virtual Outcome<std::string> request(const Reference<Action::request_deletion>&)=0;
  virtual Outcome<Deletion> status(const Reference<Action::status>&)=0;
  virtual Outcome<Deletion> execute(const Reference<Action::execute>&)=0;
};
} // namespace eon::ems::storage
