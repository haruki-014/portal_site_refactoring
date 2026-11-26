from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsPortalAdmin(BasePermission):
    # ログイン済み かつ ポータル管理者（role=admin）のみ許可
    
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_portal_admin)

class IsAdminOrAuthenticatedReadOnly(BasePermission):
    # ポータル管理者は全操作、それ以外のログインユーザーは読み取りのみ

    def has_permission(self, request, view):
        user = request.user

        # 未ログインは拒否
        if not user or not user.is_authenticated:
            return False


        # 管理者は全許可
        if user.is_portal_admin:
            return True

        # それ以外は読み取りのみ
        return request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj):
        user = request.user

        if user.is_portal_admin:
            return True

        # school を持つモデルだけ許可
        if hasattr(obj, "school"):
            return obj.school == user.school

        return False