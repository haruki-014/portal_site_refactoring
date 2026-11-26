from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()


# --- UC08: ユーザー管理 ---
class UserSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(required=False, allow_blank=True)
    # school は作成した管理者の school を自動付与するので read_only
    school = serializers.PrimaryKeyRelatedField(read_only=True)

    permissions = serializers.ListField(
        child=serializers.CharField(),
        source="portal_permissions",
        read_only=True
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "user_name",
            "role",
            "is_active",
            "permissions",
            "created_at",
            "school",
        ]
        read_only_fields = ["id", "created_at", "school"]

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


# --- パスワードリセット要求 ---
class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    # validate_email は何もせず常に成功（存在確認は View 側で対応）
    def validate_email(self, value):
        return value


# --- パスワードリセット確定 ---
class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(min_length=8)
    re_new_password = serializers.CharField(min_length=8)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["re_new_password"]:
            raise serializers.ValidationError("パスワードが一致しません。")
        return attrs
