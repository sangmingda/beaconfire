"""数据访问层；只有本层接触 `AsyncSession`，且一律经 `BaseRepository._scoped()` 限定 Workspace（docs/19 §19.3）。"""
