# Java 工程与交付

- 【推荐】从构建描述、Wrapper、CI 和运行镜像核实实际 JDK、编译目标和依赖版本。兼容 JDK 8 时同时核对可用 API，避免仅靠字节码版本判断。
- 【推荐】沿用现有模块边界。HTTP 项目可由 Controller 处理输入输出，Service 处理业务与事务，Repository 或 Mapper 负责存取。DTO/VO 隔离外部契约。纯库、批作业无需增加 Web 分层。
- 【参考】Micronaut 项目沿用其 @Controller、@Get 等注解，不引入 Spring。构建使用项目既有 Maven 或 Gradle 入口。升级时核对依赖树、冲突、资源打包和启动配置。
- 【推荐】按目标环境验证启动、优雅关闭和回滚。按负载测量 JVM 内存、连接池及线程池参数。
