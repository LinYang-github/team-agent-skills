# Java 编码与并发

## 命名与表达

- 【强制】类名用 UpperCamelCase，方法、参数和字段用 lowerCamelCase，常量用大写下划线，表达业务含义和单位。例 `UserService`、`maxRetries`、`MAX_RETRY_COUNT`。避免散落的状态码和魔法值。
- 【推荐】布尔字段如 `active` 与访问器 `isActive()` 配套。已有序列化字段、数据库列或框架映射改名时先验证兼容性。沿用项目格式化工具，注释说明限制、单位、原因及例外。

## 类型、集合与时间

- 【强制】按内容比较字符串或包装对象用 equals，可空时用 Objects.equals。`==` 比较引用。重写 equals 时保持 hashCode 一致，避免改变哈希键的判等字段。
- 【推荐】金额按业务精度选择 BigDecimal，明确舍入及 compareTo 与 equals 的差异。先处理可空值再拆箱。保留既有 nullable 契约，新增集合查询优先返回空集合，判空用 isEmpty()。
- 【推荐】明确去重、顺序、可变性和快照要求。JDK 8 保序去重可用 LinkedHashSet，避免引入目标版本不支持的 Map.of、List.of 或 Stream.toList()。遍历中删除使用迭代器支持的操作，核对 subList 与原集合的关联。
- 【推荐】JDK 8 起按语义选择 LocalDate、LocalDateTime、Instant 或 ZonedDateTime。跨时区转换明确 ZoneId。格式化优先 DateTimeFormatter，区分日历年和周基年。共享 SimpleDateFormat 有线程安全问题，方法内临时创建不能仅据此判并发错误。

## 并发判断

- 【强制】先找共享实例、写操作及并发入口。多线程修改普通 HashMap 可能破坏一致性。方法内未逃逸的局部 Map 无需改成 ConcurrentHashMap。
- 【推荐】按原子性选择 putIfAbsent、computeIfAbsent 或明确的锁。组合读写、跨键不变量和慢查询另外设计，核对空值约束、缓存失效和并发重复加载。
- 【推荐】复用项目受管执行器。自建池明确队列上限、拒绝策略、线程名、超时及关闭责任。检查任务失败是否可见、线程中断是否保留、ThreadLocal 是否清理。
