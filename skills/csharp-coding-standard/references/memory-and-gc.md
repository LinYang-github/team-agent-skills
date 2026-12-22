# 内存与 GC

## 引用、Span 与视图

- `ref T` 提供变量别名，能否存放 null 取决于 T。可选值按契约用可空类型或 Try 模式，无需为此引入指针。
- `Span<T>`/`ReadOnlySpan<T>` 是受 ref 安全规则限制的连续区域视图。不得返回指向当前栈帧或 stackalloc 的视图。托管数组在方法内创建不妨碍返回其合法视图。
- `Memory<T>`/`ReadOnlyMemory<T>` 可以作为普通字段并跨 await，数组支持的视图可让数组保持可达。池、原生缓冲区和 MemoryManager 的可用期另由租约或释放协议决定。检查等待期间是否被归还或修改，无法保证时复制快照。
- 只读视图不冻结底层内容。集合调整大小或更换存储前，结束对原有存储的依赖。

## 集合与迭代器失效

- 修改集合时确认枚举器失效规则；`List<T>` 扩容、`Remove`、排序后相关枚举器失效。
- 遍历过程中删除元素使用 `for` 循环配合索引或 `RemoveAll`，不依赖 `foreach` 内修改。
- 不把集合元素引用作为长期标识；需要稳定身份时使用领域 ID 或 `ImmutableArray<T>`。
- 并发读取集合时，只要任一线程可能修改就必须同步或使用 `ImmutableArray<T>`/`ConcurrentDictionary`。
- `IEnumerable<T>` 可能延迟执行；多次枚举重复执行源，必要时物化为 `ToList`/`ToArray`。

## 数组、缓冲区与字符串

- 优先 `T[]`、`Span<T>`、`ReadOnlySpan<T>` 和 `string`，不用裸指针传递长度不明的缓冲区。
- 边界接口同时携带数据和长度；不接受无法验证长度的 `IntPtr` 或 `byte*`。
- 使用 `.Length`、`.IsEmpty`，不通过哨兵值猜测集合状态；索引来自外部数据时先校验范围。
- 二进制数据使用 `byte`/`ReadOnlySpan<byte>`；`char` 表示 UTF-16 代码单元。
- 跨原生边界直接复制前确认布局与封送契约，并检查大小、重叠、对齐和字节序；对象序列化不得直接复制内存布局。
- 字符串默认 UTF-16；与 UTF-8 之间转换通过 `Encoding.UTF8`，不按字节截断字符序列。

## 异步与 lambda 生命周期

- 无需捕获时可用目标语言版本支持的 static lambda。捕获 this 的委托可能延长实例存活，但无法阻止 Dispose。长寿命回调应能注销，退出前等待或取消未完成任务。
- `Task`、`ValueTask`、`CancellationTokenSource`、回调注册和 `Channel` 都可能延长生命周期，设计时画出拥有关系。
- async 方法不能声明 ref、in、out 参数。按 C# 版本检查 ref 局部变量和 Span 的使用范围，跨 await 可用 Memory<T>，期间不能归还底层缓冲区。

## finalizer 与未定义行为防护

- 所有变量在使用前初始化；不读取 `out` 未赋值、未完成构造对象或已释放资源后的状态。
- 不违反类型安全；优先使用类型安全的转换，确需重解释时验证原始布局，并满足尺寸与 blittable 要求。
- 不通过 `Unsafe` API 修改只读引用，不保留指向已释放 `SafeHandle` 的观察者。
- `unsafe` 代码集中隔离并审查；`fixed` 指针只在固定作用域内使用，已分配的 GCHandle 由所有者调用 Free，不依赖 GC 偶然回收。
- ref struct 不能装箱或存入普通对象字段，可作为其他 ref struct 的实例字段，不能在 await 挂起点前后保持活跃。

## GC 与静态生命周期

- 避免可变静态对象和跨程序集静态初始化依赖；优先显式依赖注入。
- 静态可变字段需评估线程安全、重置和测试隔离；长生命周期缓存使用 `WeakReference` 或 `MemoryCache`。
- `AsyncLocal<T>`、`ThreadLocal<T>` 要评估线程池长期存活、上下文流动和异步边界。
- 单例不是生命周期设计的替代；必须说明初始化、并发、重置和测试隔离方式。
- 大对象（>= 85000 字节）进入大对象堆（LOH）；不假设 LOH 紧凑无碎片。

## pinned 与本机互操作

- pinned 对象使用 `fixed` 语句或 `GCHandleType.Pinned`，作用域最小化。
- 不长期 pin 对象；长期 pin 阻碍 GC 移动并增加碎片。
- 与本机代码互操作使用 `SafeHandle` 而非裸 `IntPtr`；所有权转移必须明确。
- 结构体布局使用 `[StructLayout]` 时记录对齐、`CharSet` 和 `Pack`，并验证跨平台一致性。

## 验证

- Debug/CI 使用 `DOTNET_GCLOG`、`GC.Collect` 测试和内存压力验证捕获泄漏。
- 并发共享内存使用静态分析和并发测试验证，不能仅靠 GC 正确性假设。
- 静态分析重点检查 `IDisposable` 未释放、可空引用、`Span` 生命周期和 `unsafe` 代码。
- 修复根因，不通过延长所有对象生命周期、全量 `SafeHandle` 或关闭检查掩盖错误。
