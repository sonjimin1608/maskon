import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:image_picker/image_picker.dart';
import 'package:maskon_core/maskon_core.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';

import '../../services/gemini_image_sheet_client.dart';
import '../../services/local_mask_library.dart';
import '../../widgets/mask_option_swatch.dart';
import '../camera/mask_try_on_screen.dart';

typedef PromptOptionChanged =
    void Function(String categoryId, String? optionId);

class FilamentTestScreen extends StatefulWidget {
  const FilamentTestScreen({super.key});

  @override
  State<FilamentTestScreen> createState() => _FilamentTestScreenState();
}

class _FilamentTestScreenState extends State<FilamentTestScreen> {
  final ImagePicker _picker = ImagePicker();
  final TextEditingController _extraRequestController = TextEditingController();
  final GeminiFrontMaskClient _geminiClient = GeminiFrontMaskClient();
  final FacePatchBundleBridge _bundleBridge =
      const MethodChannelFacePatchBundleBridge();
  final LocalMaskLibrary _library = const LocalMaskLibrary();
  final Map<String, String?> _selectedPromptOptionIds = <String, String?>{};

  bool _busy = false;
  String? _statusMessage;
  String? _lastError;
  String? _lastGeminiPrompt;
  File? _frontImage;
  LocalMaskEntry? _lastSavedMask;
  List<LocalMaskEntry> _savedMasks = const <LocalMaskEntry>[];

  @override
  void initState() {
    super.initState();
    _reloadSavedMasks();
  }

  @override
  void dispose() {
    _extraRequestController.dispose();
    super.dispose();
  }

  Future<void> _reloadSavedMasks() async {
    final masks = await _library.listMasks();
    if (!mounted) return;
    setState(() => _savedMasks = masks);
  }

  Future<void> _generateFromSelection() async {
    if (_busy) return;
    final selection = _buildPromptSelection();
    if (selection == null) {
      setState(() {
        _lastError =
            'Missing prompt categories: ${_missingPromptCategoryLabels().join(', ')}';
      });
      return;
    }

    final env = context.read<MaskonEnv>();
    final categoryPrompt = buildMaskCategoryPrompt(selection);
    setState(() {
      _busy = true;
      _statusMessage = 'Generating front image with GPT Image...';
      _lastGeminiPrompt = buildGeminiFrontMaskPrompt(categoryPrompt);
      _lastError = null;
      _frontImage = null;
      _lastSavedMask = null;
    });

    try {
      final tempRoot = await getTemporaryDirectory();
      final runDirectory = Directory(
        p.join(
          tempRoot.path,
          'maskon_front_mask_${DateTime.now().millisecondsSinceEpoch}',
        ),
      );
      final generated = await _geminiClient.generateFrontMask(
        apiKey: env.gptImageApiKey,
        userPrompt: categoryPrompt,
        outputDirectory: runDirectory,
        onStatus: _setStatus,
      );
      await _saveAsFacePatchBundle(
        generated.frontMaskFile,
        name: 'GPT Image mask',
      );
    } catch (e) {
      if (!mounted) return;
      setState(() => _lastError = _friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _generateFromGallery() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _statusMessage = 'Waiting for front image selection...';
      _lastGeminiPrompt = null;
      _lastError = null;
      _frontImage = null;
      _lastSavedMask = null;
    });

    try {
      final picked = await _picker.pickImage(
        source: ImageSource.gallery,
        imageQuality: 100,
      );
      if (picked == null) return;
      await _saveAsFacePatchBundle(File(picked.path), name: 'Gallery mask');
    } catch (e) {
      if (!mounted) return;
      setState(() => _lastError = _friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _saveAsFacePatchBundle(
    File frontImage, {
    required String name,
  }) async {
    final maskId = _library.newMaskId();
    final bundleDir = await _library.createBundleDirectory(maskId);
    _setStatus('Detecting MediaPipe landmarks and baking bundle...');
    final result = await _bundleBridge.createFacePatchBundle(
      frontImagePath: frontImage.path,
      outputDir: bundleDir.path,
      maskId: maskId,
    );
    final entry = await _library.saveMetadata(
      maskId: result.maskId,
      bundleDir: result.bundleDir,
      name: name,
      sourceImagePath: p.join(result.bundleDir, 'mask.face.jpg'),
    );
    await _reloadSavedMasks();
    if (!mounted) return;
    setState(() {
      _frontImage = File(p.join(result.bundleDir, 'mask.face.jpg'));
      _lastSavedMask = entry;
      _statusMessage = 'Saved mask: ${entry.maskId}';
    });
  }

  MaskPromptSelection? _buildPromptSelection() {
    MaskPromptOption? option(String categoryId) {
      for (final category in maskPromptCategories) {
        if (category.id == categoryId) {
          return category.optionById(_selectedPromptOptionIds[categoryId]);
        }
      }
      return null;
    }

    final gender = option('gender');
    final style = option('style');
    final mood = option('mood');
    final faceShape = option('faceShape');
    final eyes = option('eyes');
    final expression = option('expression');
    final skinTone = option('skinTone');
    final bangs = option('bangs');
    final colorTheme = option('colorTheme');

    if (gender == null ||
        style == null ||
        mood == null ||
        faceShape == null ||
        eyes == null ||
        expression == null ||
        skinTone == null ||
        bangs == null ||
        colorTheme == null) {
      return null;
    }

    return MaskPromptSelection(
      gender: gender,
      style: style,
      mood: mood,
      faceShape: faceShape,
      eyes: eyes,
      expression: expression,
      skinTone: skinTone,
      bangs: bangs,
      colorTheme: colorTheme,
      extraRequest: _extraRequestController.text,
    );
  }

  List<String> _missingPromptCategoryLabels() => <String>[
    for (final category in maskPromptCategories)
      if (category.optionById(_selectedPromptOptionIds[category.id]) == null)
        category.labelKo,
  ];

  void _setStatus(String message) {
    if (!mounted) return;
    setState(() => _statusMessage = message);
  }

  void _openTryOn(LocalMaskEntry entry) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => MaskTryOnScreen(
          maskId: entry.maskId,
          localBundleDir: entry.bundleDir,
        ),
      ),
    );
  }

  String _friendlyError(Object error) {
    if (error is GeminiFrontMaskException) return error.message;
    if (error is PlatformException) return '${error.code}: ${error.message}';
    if (error is DioException) {
      final status = error.response?.statusCode;
      if (status != null) {
        return 'GPT Image HTTP error $status: ${error.response?.data}';
      }
      return 'GPT Image network error: ${error.message}';
    }
    return '$error';
  }

  @override
  Widget build(BuildContext context) {
    final canOpenTryOn = _lastSavedMask != null;
    return Scaffold(
      appBar: AppBar(title: const Text('Front Mask Generator')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: <Widget>[
                FilledButton.icon(
                  onPressed: _busy ? null : _generateFromSelection,
                  icon: const Icon(Icons.auto_awesome),
                  label: const Text('Generate'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _generateFromGallery,
                  icon: const Icon(Icons.photo_library),
                  label: const Text('Pick Front Image'),
                ),
                FilledButton.tonalIcon(
                  onPressed: canOpenTryOn
                      ? () => _openTryOn(_lastSavedMask!)
                      : null,
                  icon: const Icon(Icons.face_retouching_natural),
                  label: const Text('View in AR'),
                ),
              ],
            ),
            if (_busy) ...const <Widget>[
              SizedBox(height: 12),
              LinearProgressIndicator(minHeight: 2),
            ],
            if (_statusMessage != null) ...<Widget>[
              const SizedBox(height: 12),
              Text(_statusMessage!),
            ],
            if (_lastError != null) ...<Widget>[
              const SizedBox(height: 12),
              Text(
                _lastError!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ],
            const SizedBox(height: 20),
            for (final category in maskPromptCategories) ...<Widget>[
              _PromptCategoryDropdown(
                category: category,
                value: _selectedPromptOptionIds[category.id],
                onChanged: (optionId) {
                  setState(() {
                    _selectedPromptOptionIds[category.id] = optionId;
                  });
                },
              ),
              const SizedBox(height: 10),
            ],
            TextField(
              controller: _extraRequestController,
              minLines: 2,
              maxLines: 4,
              decoration: const InputDecoration(
                labelText: 'Extra request',
                border: OutlineInputBorder(),
              ),
            ),
            if (_frontImage != null) ...<Widget>[
              const SizedBox(height: 20),
              AspectRatio(
                aspectRatio: 1,
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    border: Border.all(color: Theme.of(context).dividerColor),
                  ),
                  child: Image.file(_frontImage!, fit: BoxFit.contain),
                ),
              ),
            ],
            if (_lastGeminiPrompt != null) ...<Widget>[
              const SizedBox(height: 20),
              SelectableText(_lastGeminiPrompt!),
            ],
            if (_savedMasks.isNotEmpty) ...<Widget>[
              const SizedBox(height: 24),
              Text(
                'Saved masks',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              for (final mask in _savedMasks)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(mask.name),
                  subtitle: Text(mask.maskId),
                  trailing: IconButton(
                    icon: const Icon(Icons.face_retouching_natural),
                    tooltip: 'View in AR',
                    onPressed: () => _openTryOn(mask),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _PromptCategoryDropdown extends StatelessWidget {
  const _PromptCategoryDropdown({
    required this.category,
    required this.value,
    required this.onChanged,
  });

  final MaskPromptCategory category;
  final String? value;
  final ValueChanged<String?> onChanged;

  @override
  Widget build(BuildContext context) {
    return DropdownButtonFormField<String>(
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: category.labelKo,
        border: const OutlineInputBorder(),
      ),
      items: <DropdownMenuItem<String>>[
        for (final option in category.options)
          DropdownMenuItem<String>(
            value: option.id,
            child: _PromptOptionLabel(option: option),
          ),
      ],
      onChanged: onChanged,
    );
  }
}

class _PromptOptionLabel extends StatelessWidget {
  const _PromptOptionLabel({required this.option});

  final MaskPromptOption option;

  @override
  Widget build(BuildContext context) {
    final swatch = maskOptionSwatchColors(option.id);
    if (swatch == null) return Text(option.labelKo);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        MaskOptionSwatch(colors: swatch, size: 16),
        const SizedBox(width: 8),
        Flexible(child: Text(option.labelKo)),
      ],
    );
  }
}
