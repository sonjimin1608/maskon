import '../services/supabase_serialization.dart';

class UserModel {
  final String uid;
  final String username;
  final String displayName;
  final String email;
  final String bio;
  final String profileImageUrl;
  final int followers;
  final int following;
  final int postCount;
  final DateTime createdAt;

  const UserModel({
    required this.uid,
    required this.username,
    required this.displayName,
    required this.email,
    this.bio = '',
    this.profileImageUrl = '',
    this.followers = 0,
    this.following = 0,
    this.postCount = 0,
    required this.createdAt,
  });

  factory UserModel.fromRow(Map<String, dynamic> row) {
    return UserModel(
      uid: parseSupabaseString(row['id'] ?? row['uid']),
      username: parseSupabaseString(row['username']),
      displayName: parseSupabaseString(
        row['display_name'] ?? row['displayName'],
      ),
      email: parseSupabaseString(row['email']),
      bio: parseSupabaseString(row['bio']),
      profileImageUrl: parseSupabaseString(
        row['profile_image_url'] ?? row['profileImageUrl'],
      ),
      followers: parseSupabaseInt(row['followers']),
      following: parseSupabaseInt(row['following']),
      postCount: parseSupabaseInt(row['post_count'] ?? row['postCount']),
      createdAt: parseSupabaseDateTime(row['created_at'] ?? row['createdAt']),
    );
  }

  Map<String, dynamic> toRow() {
    return {
      'id': uid,
      'username': username,
      'display_name': displayName,
      'email': email,
      'bio': bio,
      'profile_image_url': profileImageUrl,
      'followers': followers,
      'following': following,
      'post_count': postCount,
      'created_at': createdAt.toIso8601String(),
    };
  }

  UserModel copyWith({
    String? uid,
    String? username,
    String? displayName,
    String? email,
    String? bio,
    String? profileImageUrl,
    int? followers,
    int? following,
    int? postCount,
    DateTime? createdAt,
  }) {
    return UserModel(
      uid: uid ?? this.uid,
      username: username ?? this.username,
      displayName: displayName ?? this.displayName,
      email: email ?? this.email,
      bio: bio ?? this.bio,
      profileImageUrl: profileImageUrl ?? this.profileImageUrl,
      followers: followers ?? this.followers,
      following: following ?? this.following,
      postCount: postCount ?? this.postCount,
      createdAt: createdAt ?? this.createdAt,
    );
  }
}
