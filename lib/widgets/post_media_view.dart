import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

import '../config/theme.dart';
import '../models/post_model.dart';

class PostMediaView extends StatelessWidget {
  const PostMediaView({
    super.key,
    required this.post,
    this.fit = BoxFit.cover,
    this.autoPlay = false,
    this.showPlayOverlay = true,
    this.muted = false,
    this.posterOnly = false,
  });

  final PostModel post;
  final BoxFit fit;
  final bool autoPlay;
  final bool showPlayOverlay;
  final bool muted;
  final bool posterOnly;

  @override
  Widget build(BuildContext context) {
    if (post.isVideo) {
      if (posterOnly) {
        return _VideoPoster(
          post: post,
          fit: fit,
          showPlayOverlay: showPlayOverlay,
        );
      }
      return _NetworkVideoPlayer(
        url: post.imageUrl,
        fit: fit,
        autoPlay: autoPlay,
        showPlayOverlay: showPlayOverlay,
        muted: muted,
      );
    }

    return CachedNetworkImage(
      imageUrl: post.imageUrl,
      fit: fit,
      width: double.infinity,
      height: double.infinity,
      placeholder: (context, url) => const Center(
        child: CircularProgressIndicator(strokeWidth: 2, color: AppTheme.pink),
      ),
      errorWidget: (context, url, error) => const Center(
        child: Icon(
          Icons.broken_image_outlined,
          size: 40,
          color: AppTheme.textOnCardMut,
        ),
      ),
    );
  }
}

class _VideoPoster extends StatelessWidget {
  const _VideoPoster({
    required this.post,
    required this.fit,
    required this.showPlayOverlay,
  });

  final PostModel post;
  final BoxFit fit;
  final bool showPlayOverlay;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        if (post.thumbnailUrl.isNotEmpty)
          CachedNetworkImage(
            imageUrl: post.thumbnailUrl,
            fit: fit,
            width: double.infinity,
            height: double.infinity,
            placeholder: (context, url) =>
                const ColoredBox(color: AppTheme.cardBgDeep),
            errorWidget: (context, url, error) =>
                _NetworkVideoStill(url: post.imageUrl, fit: fit),
          )
        else
          _NetworkVideoStill(url: post.imageUrl, fit: fit),
        if (showPlayOverlay)
          const Center(
            child: Icon(Icons.play_circle_fill, size: 58, color: Colors.white),
          ),
      ],
    );
  }
}

class _VideoPosterFallback extends StatelessWidget {
  const _VideoPosterFallback();

  @override
  Widget build(BuildContext context) {
    return const ColoredBox(
      color: AppTheme.cardBgDeep,
      child: Center(
        child: Icon(Icons.videocam, size: 42, color: AppTheme.textOnCardMut),
      ),
    );
  }
}

class _NetworkVideoStill extends StatefulWidget {
  const _NetworkVideoStill({required this.url, required this.fit});

  final String url;
  final BoxFit fit;

  @override
  State<_NetworkVideoStill> createState() => _NetworkVideoStillState();
}

class _NetworkVideoStillState extends State<_NetworkVideoStill> {
  late VideoPlayerController _controller;
  bool _hasError = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant _NetworkVideoStill oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.url != widget.url) {
      _controller.dispose();
      _load();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _load() {
    _hasError = false;
    _controller =
        VideoPlayerController.networkUrl(
            Uri.parse(widget.url),
            videoPlayerOptions: VideoPlayerOptions(mixWithOthers: true),
          )
          ..initialize()
              .then((_) async {
                await _controller.setVolume(0);
                final duration = _controller.value.duration;
                if (duration > const Duration(milliseconds: 600)) {
                  await _controller.seekTo(const Duration(milliseconds: 500));
                }
                if (mounted) setState(() {});
              })
              .catchError((_) {
                if (mounted) setState(() => _hasError = true);
              });
  }

  @override
  Widget build(BuildContext context) {
    if (_hasError || !_controller.value.isInitialized) {
      return const _VideoPosterFallback();
    }

    final videoSize = _controller.value.size;
    return ClipRect(
      child: FittedBox(
        fit: widget.fit,
        child: SizedBox(
          width: videoSize.width,
          height: videoSize.height,
          child: VideoPlayer(_controller),
        ),
      ),
    );
  }
}

class _NetworkVideoPlayer extends StatefulWidget {
  const _NetworkVideoPlayer({
    required this.url,
    required this.fit,
    required this.autoPlay,
    required this.showPlayOverlay,
    required this.muted,
  });

  final String url;
  final BoxFit fit;
  final bool autoPlay;
  final bool showPlayOverlay;
  final bool muted;

  @override
  State<_NetworkVideoPlayer> createState() => _NetworkVideoPlayerState();
}

class _NetworkVideoPlayerState extends State<_NetworkVideoPlayer> {
  late VideoPlayerController _controller;
  bool _hasError = false;
  bool _lastIsInitialized = false;
  bool _lastIsPlaying = false;
  bool _lastHasControllerError = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant _NetworkVideoPlayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.url != widget.url) {
      _controller.removeListener(_handleControllerChanged);
      _controller.dispose();
      _load();
    } else if (oldWidget.autoPlay != widget.autoPlay ||
        oldWidget.muted != widget.muted) {
      _applyPlaybackOptions();
    }
  }

  @override
  void dispose() {
    _controller.removeListener(_handleControllerChanged);
    _controller.dispose();
    super.dispose();
  }

  void _load() {
    _hasError = false;
    _lastIsInitialized = false;
    _lastIsPlaying = false;
    _lastHasControllerError = false;
    _controller =
        VideoPlayerController.networkUrl(
            Uri.parse(widget.url),
            videoPlayerOptions: VideoPlayerOptions(mixWithOthers: true),
          )
          ..addListener(_handleControllerChanged)
          ..setLooping(true)
          ..initialize()
              .then((_) {
                _applyPlaybackOptions();
                if (mounted) setState(() {});
              })
              .catchError((_) {
                if (mounted) setState(() => _hasError = true);
              });
  }

  void _applyPlaybackOptions() {
    if (!_controller.value.isInitialized) {
      return;
    }
    _controller.setVolume(widget.muted ? 0 : 1);
    if (widget.autoPlay && !_controller.value.isPlaying) {
      _controller.play().catchError((_) {
        if (mounted) setState(() => _hasError = true);
      });
    }
  }

  Future<void> _togglePlay() async {
    if (!_controller.value.isInitialized) {
      return;
    }
    try {
      if (_controller.value.isPlaying) {
        await _controller.pause();
      } else {
        await _controller.play();
      }
    } catch (_) {
      if (mounted) setState(() => _hasError = true);
    }
  }

  void _handleControllerChanged() {
    if (!mounted) {
      return;
    }
    final value = _controller.value;
    final hasControllerError = value.hasError;
    if (value.isInitialized == _lastIsInitialized &&
        value.isPlaying == _lastIsPlaying &&
        hasControllerError == _lastHasControllerError) {
      return;
    }
    setState(() {
      _lastIsInitialized = value.isInitialized;
      _lastIsPlaying = value.isPlaying;
      _lastHasControllerError = hasControllerError;
      if (hasControllerError) {
        _hasError = true;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_hasError) {
      return const Center(
        child: Icon(
          Icons.videocam_off_outlined,
          size: 42,
          color: AppTheme.textOnCardMut,
        ),
      );
    }

    if (!_controller.value.isInitialized) {
      return const Center(
        child: CircularProgressIndicator(strokeWidth: 2, color: AppTheme.pink),
      );
    }

    final videoSize = _controller.value.size;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: _togglePlay,
      child: Stack(
        fit: StackFit.expand,
        children: [
          ClipRect(
            child: FittedBox(
              fit: widget.fit,
              child: SizedBox(
                width: videoSize.width,
                height: videoSize.height,
                child: VideoPlayer(_controller),
              ),
            ),
          ),
          if (widget.showPlayOverlay && !_controller.value.isPlaying)
            const Center(
              child: Icon(
                Icons.play_circle_fill,
                size: 58,
                color: Colors.white,
              ),
            ),
        ],
      ),
    );
  }
}
