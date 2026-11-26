from rest_framework.permissions import BasePermission, SAFE_METHODS


def _belongs_to_school(user) -> bool:
    # ログイン済み かつ スクールに所属している
    return bool(user and user.is_authenticated and user.school_id)


class IsPortalAdmin(BasePermission):
    # ログイン済み かつ ポータル管理者（role=admin）のみ許可
    
    def has_permission(self, request, view):
        user = request.user
        return _belongs_to_school(user) and user.is_portal_admin

class IsAdminOrAuthenticatedReadOnly(BasePermission):
    # ポータル管理者は全操作、それ以外のログインユーザーは読み取りのみ

    def has_permission(self, request, view):
        user = request.user

        # 未ログイン・スクール未所属は拒否
        if not _belongs_to_school(user):
            return False


        # 管理者は全許可
        if user.is_portal_admin:
            return True

        # それ以外は読み取りのみ
        return request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj):
        user = request.user

        return getattr(obj, "school_id", None) == user.school_id