import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

class LocalMaskEntry {
  const LocalMaskEntry({
    required this.maskId,
    required this.name,
    required this.bundleDir,
    required this.createdAt,
    this.sourceImagePath,
  });

  final String maskId;
  final String name;
  final String bundleDir;
  final DateTime createdAt;
  final String? sourceImagePath;

  File get manifestFile => File(p.join(bundleDir, 'mask.bundle.json'));

  Map<String, Object?> toJson() => <String, Object?>{
    'maskId': maskId,
    'name': name,
    'bundleDir': bundleDir,
    'createdAt': createdAt.toUtc().toIso8601String(),
    if (sourceImagePath != null) 'sourceImagePath': sourceImagePath,
  };

  static LocalMaskEntry? fromJson(Map<String, Object?> json, Directory dir) {
    final maskId = json['maskId'] as String?;
    final name = json['name'] as String?;
    final createdAtRaw = json['createdAt'] as String?;
    if (maskId == null || name == null || createdAtRaw == null) return null;
    final createdAt = DateTime.tryParse(createdAtRaw);
    if (createdAt == null) return null;
    return LocalMaskEntry(
      maskId: maskId,
      name: name,
      bundleDir: (json['bundleDir'] as String?) ?? dir.path,
      createdAt: createdAt,
      sourceImagePath: json['sourceImagePath'] as String?,
    );
  }
}

class LocalMaskLibrary {
  const LocalMaskLibrary({Future<Directory> Function()? rootDirectoryFactory})
    : _rootDirectoryFactory = rootDirectoryFactory;

  static const String rootFolderName = 'generated_masks';
  static const String metaFileName = 'meta.json';

  final Future<Directory> Function()? _rootDirectoryFactory;

  String newMaskId() => 'local_${DateTime.now().millisecondsSinceEpoch}';

  Future<Directory> rootDirectory() async {
    final override = _rootDirectoryFactory;
    if (override != null) {
      final root = await override();
      if (!await root.exists()) {
        await root.create(recursive: true);
      }
      return root;
    }
    final docs = await getApplicationDocumentsDirectory();
    final root = Directory(p.join(docs.path, rootFolderName));
    if (!await root.exists()) {
      await root.create(recursive: true);
    }
    return root;
  }

  Future<Directory> createBundleDirectory(String maskId) async {
    final root = await rootDirectory();
    final dir = Directory(p.join(root.path, maskId));
    if (!await dir.exists()) {
      await dir.create(recursive: true);
    }
    return dir;
  }

  Future<LocalMaskEntry> saveMetadata({
    required String maskId,
    required String bundleDir,
    required String name,
    String? sourceImagePath,
  }) async {
    final dir = Directory(bundleDir);
    final entry = LocalMaskEntry(
      maskId: maskId,
      name: name,
      bundleDir: dir.path,
      createdAt: DateTime.now().toUtc(),
      sourceImagePath: sourceImagePath,
    );
    await File(p.join(dir.path, metaFileName)).writeAsString(
      const JsonEncoder.withIndent('  ').convert(entry.toJson()),
      flush: true,
    );
    return entry;
  }

  Future<List<LocalMaskEntry>> listMasks() async {
    final root = await rootDirectory();
    final entries = <LocalMaskEntry>[];
    await for (final entity in root.list(followLinks: false)) {
      if (entity is! Directory) continue;
      final meta = File(p.join(entity.path, metaFileName));
      final manifest = File(p.join(entity.path, 'mask.bundle.json'));
      if (!await meta.exists() || !await manifest.exists()) continue;
      try {
        final decoded = jsonDecode(await meta.readAsString());
        if (decoded is! Map) continue;
        final entry = LocalMaskEntry.fromJson(
          decoded.cast<String, Object?>(),
          entity,
        );
        if (entry != null) entries.add(entry);
      } catch (_) {
        continue;
      }
    }
    entries.sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return entries;
  }
}
