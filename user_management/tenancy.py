class SchoolScopedQuerysetMixin:
    # 所属スクール以外にアクセスする必要はないのでは
    # ViewSet が扱うデータを、ログインユーザーと同じスクールのものに限定する。

    def get_queryset(self):
        qs = super().get_queryset()
        school_id = getattr(self.request.user, "school_id", None)
        if school_id is None:
            return qs.none()
        return qs.filter(school_id=school_id)