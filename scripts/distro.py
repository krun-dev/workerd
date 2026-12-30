#!/usr/bin/env python3
"""Build a pinned workerd plus an ordered patch series. Python stdlib only."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import versioning

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / 'upstream/workerd'
BUILD = ROOT / '.build'
SOURCE = BUILD / 'workerd'
TARGET = '//src/workerd/server:workerd'


def run(args, cwd=ROOT, **kwargs):
    print('+ ' + ' '.join(map(str, args)), flush=True)
    return subprocess.run(list(map(str, args)), cwd=cwd, check=True, **kwargs)


def output(args, cwd=ROOT):
    return subprocess.check_output(list(map(str, args)), cwd=cwd, text=True).strip()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def patch_inputs(directory):
    names = []
    for name in (directory / 'series').read_text().splitlines():
        name = name.strip()
        if not name or name.startswith('#'):
            continue
        if Path(name).name != name or not name.endswith('.patch'):
            raise RuntimeError('Each series entry must be a patch filename, without directories.')
        if name in names:
            raise RuntimeError(f'Duplicate patch in series: {name}')
        names.append(name)
    if not names:
        raise RuntimeError('Empty patch series.')
    unused = sorted(p.name for p in directory.glob('*.patch') if p.name not in names)
    if unused:
        raise RuntimeError(f'Unlisted patches: {", ".join(unused)}')
    return [{'file': name, 'sha256': sha(directory / name)} for name in names]


def inputs():
    if not (UPSTREAM / '.git').exists():
        raise RuntimeError('Run git submodule update --init --recursive first.')
    if output(['git', 'status', '--porcelain'], UPSTREAM):
        raise RuntimeError('Keep the upstream submodule clean; maintain changes in patches/.')
    commit = output(['git', 'rev-parse', 'HEAD'], UPSTREAM)
    entry = output(['git', 'ls-files', '--stage', 'upstream/workerd']).split()
    if len(entry) < 2 or entry[0] != '160000' or entry[1] != commit:
        raise RuntimeError('Submodule checkout differs from the gitlink. Stage the intended upstream revision.')
    version = (ROOT / 'VERSION').read_text().strip()
    upstream_version = versioning.upstream_version(UPSTREAM)
    versioning.validate(version, upstream_version)
    bazel_version = (UPSTREAM / '.bazelversion').read_text().strip()
    dockerfile = (ROOT / 'docker/Dockerfile.build').read_text()
    if f'/bazel-{bazel_version}-linux-' not in dockerfile:
        raise RuntimeError(f'Build image must use upstream Bazel {bazel_version}.')
    patches = patch_inputs(ROOT / 'patches')
    files = ['scripts/distro.py', 'scripts/versioning.py', 'docker/Dockerfile.build',
             'tests/integration.py', 'tests/memory_integration.py', 'tests/loader_memory_integration.py',
             'tests/cpu_metrics_integration.py', 'tests/memory_metrics_integration.py']
    files += [str(p.relative_to(ROOT)) for p in sorted((ROOT / 'tests/fixtures').iterdir()) if p.is_file()]
    return {'version': version, 'upstream_version': upstream_version,
            'upstream_commit': commit, 'bazel_version': bazel_version, 'patches': patches,
            'recipe': {p: sha(ROOT / p) for p in files}}


def next_version():
    if output(['git', 'status', '--porcelain'], UPSTREAM):
        raise RuntimeError('Keep the upstream submodule clean before selecting a version.')
    version = versioning.next_version(
        versioning.upstream_version(UPSTREAM), (ROOT / 'VERSION').read_text().strip(),
        output(['git', 'tag', '--list', 'v*-krun.*']).splitlines())
    (ROOT / 'VERSION').write_text(version + '\n')
    print('Next distribution version:', version)


def prepare():
    data = inputs()
    BUILD.mkdir(exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='source-', dir=BUILD))
    try:
        archive = BUILD / 'upstream.tar'
        run(['git', 'archive', '--format=tar', '-o', archive, data['upstream_commit']], cwd=UPSTREAM)
        run(['tar', '-xf', archive, '-C', staging])
        archive.unlink()
        env = os.environ.copy()
        # The exported source is intentionally outside Git; don't discover the outer repo.
        env['GIT_CEILING_DIRECTORIES'] = str(BUILD)
        for patch in data['patches']:
            path = ROOT / 'patches' / patch['file']
            run(['git', 'apply', '--check', path], cwd=staging, env=env)
            run(['git', 'apply', path], cwd=staging, env=env)
        if SOURCE.exists():
            shutil.rmtree(SOURCE)
        staging.rename(SOURCE)
        write_json(BUILD / 'inputs.json', data)
        for stale in ['build.json', 'test.json']:
            (BUILD / stale).unlink(missing_ok=True)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print('Prepared clean upstream + patches:', SOURCE)


def native_arch():
    arch = platform.machine().lower()
    if arch in ('x86_64', 'amd64'):
        return 'amd64', 'x86_64', '64'
    if arch in ('aarch64', 'arm64'):
        return 'arm64', 'aarch64', 'arm64'
    raise RuntimeError(f'Unsupported build architecture: {arch}')


def published_flags(flags):
    # Cache directories and local execution options do not affect the binary.
    omitted_exact = {'--nobuild_runfile_links', '--noexperimental_check_external_repository_files'}
    return [flag for flag in flags
            if flag not in omitted_exact and not flag.startswith(('--repository_cache=', '--disk_cache='))]


def build():
    docker_arch, machine, _ = native_arch()
    prepare()
    bazel_version = (UPSTREAM / '.bazelversion').read_text().strip()
    native = os.environ.get('WORKERD_BUILD_NATIVE') == '1'
    if native:
        if platform.system() != 'Linux' or output(['bazel', '--version']) != f'bazel {bazel_version}':
            raise RuntimeError(f'Native builds require Linux and Bazel {bazel_version}.')
        image = 'native'
        image_id = 'sha256:' + sha(shutil.which('bazel'))
    else:
        image = os.environ.get('WORKERD_BUILD_IMAGE', f'workerd-builder:ubuntu24-bazel{bazel_version}-{docker_arch}')
        if 'WORKERD_BUILD_IMAGE' not in os.environ:
            run(['docker', 'build', '--platform', f'linux/{docker_arch}', '-f', 'docker/Dockerfile.build', '-t', image, 'docker'])
        image_id = output(['docker', 'image', 'inspect', '--format', '{{.Id}}', image])
    cache = Path(os.environ.get('WORKERD_BUILD_CACHE', str(BUILD / 'cache'))).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    jobs = int(os.environ.get('WORKERD_BUILD_JOBS', '4'))
    memory = int(os.environ.get('WORKERD_BUILD_MEMORY_MB', '8000'))
    if jobs < 1 or memory < 1024:
        raise RuntimeError('Use positive jobs and at least 1024 MiB build memory.')
    cache_root = cache if native else Path('/cache')
    flags = [f'--repository_cache={cache_root}/repository',
             '--nobuild_runfile_links',
             '--noexperimental_check_external_repository_files',
             '--config=release_linux', '--strip=always',
             '--@v8//:v8_enable_pointer_compression_shared_cage=False',
             f'--jobs={jobs}', f'--local_resources=memory={memory}']
    if os.environ.get('WORKERD_BUILD_ACTION_CACHE') == '1':
        flags.append(f'--disk_cache={cache_root}/actions')
    flags.append(TARGET)
    staged_binary = BUILD / 'workerd-release.new'
    staged_binary.unlink(missing_ok=True)
    if native:
        network = 'native'
        run(['bazel', f'--output_user_root={cache}/bazel', '--batch', 'build', *flags], cwd=SOURCE)
        shutil.copyfile(SOURCE / 'bazel-bin/src/workerd/server/workerd', staged_binary)
    else:
        network = os.environ.get('WORKERD_BUILD_NETWORK', 'bridge')
        proxy_args = []
        for key in ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
                    'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy']:
            if key in os.environ:
                proxy_args += ['-e', key]  # Pass by name so credentials never appear in command logs.
        run(['docker', 'run', '--rm', f'--platform=linux/{docker_arch}',
             '--network', network, *proxy_args,
             '--user', f'{os.getuid()}:{os.getgid()}', '-e', 'HOME=/tmp',
             '-v', f'{ROOT}:/repo', '-v', f'{cache}:/cache',
             '-w', '/repo/.build/workerd', image,
             'bazel', '--output_user_root=/cache/bazel', '--batch', 'build', *flags])
        # bazel-bin is a symlink into a container path. Copy the binary while that path is mounted.
        run(['docker', 'run', '--rm', f'--platform=linux/{docker_arch}',
             '--user', f'{os.getuid()}:{os.getgid()}',
             '-v', f'{ROOT}:/repo', '-v', f'{cache}:/cache', image,
             'cp', '/repo/.build/workerd/bazel-bin/src/workerd/server/workerd', '/repo/.build/workerd-release.new'])
    binary = BUILD / 'workerd-release'
    staged_binary.chmod(0o755)
    staged_binary.replace(binary)
    data = json.loads((BUILD / 'inputs.json').read_text())
    data.update({'binary_sha256': sha(binary), 'build_image': image, 'build_image_id': image_id,
                 'bazel_flags': published_flags(flags), 'platform': f'linux-{machine}',
                 'build_network': network,
                 'libc_baseline': 'upstream-pinned Linux sysroot',
                 'distro_commit': output(['git', 'rev-parse', 'HEAD']),
                 'distro_dirty': bool(output(['git', 'status', '--porcelain']))})
    write_json(BUILD / 'build.json', data)


def test(binary=None):
    if platform.system() != 'Linux':
        raise RuntimeError('Integration tests require a native Linux host.')
    native_arch()
    binary = Path(binary or BUILD / 'workerd-release').resolve()
    # Fixed test ports are owned only by this test run. Fail before starting if unavailable.
    import socket
    sockets = []
    try:
        for port in [18871, 18872, 18873]:
            sock = socket.socket()
            sockets.append(sock)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
    finally:
        for sock in sockets:
            sock.close()
    directory = BUILD / 'test-run'
    if directory.exists():
        shutil.rmtree(directory)
    shutil.copytree(ROOT / 'tests/fixtures', directory)
    shutil.copy2(ROOT / 'tests/integration.py', directory / 'integration.py')
    shutil.copy2(ROOT / 'tests/memory_integration.py', directory / 'memory_integration.py')
    shutil.copy2(ROOT / 'tests/loader_memory_integration.py', directory / 'loader_memory_integration.py')
    shutil.copy2(ROOT / 'tests/cpu_metrics_integration.py', directory / 'cpu_metrics_integration.py')
    shutil.copy2(ROOT / 'tests/memory_metrics_integration.py', directory / 'memory_metrics_integration.py')
    (BUILD / 'test.json').unlink(missing_ok=True)
    env = os.environ.copy()
    for key in list(env):
        if key.startswith('WORKERD_EXPERIMENTAL_'):
            del env[key]
    # Tests address only local Workers, even when dependency downloads need a proxy.
    env['NO_PROXY'] = env['no_proxy'] = '127.0.0.1,localhost'
    run([binary, 'test', directory / 'redirect.capnp'], env=env)
    # Exercise the same handlers through the memory budget and WebSocket revocation wrappers.
    run([binary, 'test', directory / 'redirect.capnp'],
        env={**env, 'WORKERD_EXPERIMENTAL_MEMORY_MB': '128'})
    run([binary, 'test', '--experimental', directory / 'native-memory.capnp'], env=env)
    run([sys.executable, directory / 'integration.py', binary], env=env)
    results = json.loads((directory / 'results.json').read_text())
    if len(results['checks']) != 20 or not all(results['checks'].values()):
        raise RuntimeError('CPU budget integration checks failed.')
    run([sys.executable, directory / 'memory_integration.py', binary], env=env)
    memory = json.loads((directory / 'memory-results.json').read_text())
    if len(memory['checks']) != 25 or not all(memory['checks'].values()):
        raise RuntimeError('Memory budget integration checks failed.')
    run([sys.executable, directory / 'loader_memory_integration.py', binary], env=env)
    loader_memory = json.loads((directory / 'loader-memory-results.json').read_text())
    if len(loader_memory['checks']) != 21 or not all(loader_memory['checks'].values()):
        raise RuntimeError('Dynamic WorkerLoader memory integration checks failed.')
    run([sys.executable, directory / 'cpu_metrics_integration.py', binary], env=env)
    cpu_metrics = json.loads((directory / 'cpu-metrics-results.json').read_text())
    if len(cpu_metrics['checks']) != 5 or not all(cpu_metrics['checks'].values()):
        raise RuntimeError('CPU metrics integration checks failed.')
    run([sys.executable, directory / 'memory_metrics_integration.py', binary], env=env)
    memory_metrics = json.loads((directory / 'memory-metrics-results.json').read_text())
    if len(memory_metrics['checks']) != 6 or not all(memory_metrics['checks'].values()):
        raise RuntimeError('Memory metrics integration checks failed.')
    write_json(BUILD / 'test.json', {'binary_sha256': sha(binary), 'inputs': inputs(),
                                   'checks': results['checks'], 'memory_checks': memory['checks'],
                                   'loader_memory_checks': loader_memory['checks'],
                                   'cpu_metrics_checks': cpu_metrics['checks'],
                                   'memory_metrics_checks': memory_metrics['checks'],
                                   'kernel': platform.release().split('-', 1)[0]})


def archive_member(info):
    info.uid = info.gid = 0
    info.uname = info.gname = ''
    return info


def package():
    binary = BUILD / 'workerd-release'
    build_data = json.loads((BUILD / 'build.json').read_text())
    tests = json.loads((BUILD / 'test.json').read_text())
    current = inputs()
    if any(build_data[k] != v for k, v in current.items()) or tests['inputs'] != current:
        raise RuntimeError('Source/recipe changed after build or tests; rebuild before packaging.')
    if build_data['binary_sha256'] != sha(binary) or tests['binary_sha256'] != sha(binary):
        raise RuntimeError('Tests and build must describe this exact binary.')
    if output(['git', 'status', '--porcelain']) or build_data['distro_dirty']:
        raise RuntimeError('Release packaging requires a clean, committed distribution repository.')
    if build_data['distro_commit'] != output(['git', 'rev-parse', 'HEAD']):
        raise RuntimeError('Distribution commit changed since build.')
    _, machine, asset_arch = native_arch()
    if build_data.get('platform') != f'linux-{machine}':
        raise RuntimeError('Build architecture does not match the native test and package host.')
    name = f"workerd-{current['version']}-linux-{machine}"
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='package-', dir=BUILD) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        shutil.copy2(binary, stage / 'workerd')
        (stage / 'workerd').chmod(0o755)
        shutil.copy2(UPSTREAM / 'LICENSE', stage / 'LICENSE.workerd')
        for item in ['README.md', 'CHANGES.md', 'VERSION']:
            shutil.copy2(ROOT / item, stage / item)
        shutil.copytree(ROOT / 'patches', stage / 'patches')
        write_json(stage / 'build-info.json', build_data)
        write_json(stage / 'test-info.json', tests)
        with tarfile.open(dist / f'{name}.tar.gz', 'w:gz') as archive:
            archive.add(stage, arcname=name, filter=archive_member)
    shutil.copy2(BUILD / 'build.json', dist / f'{name}.build-info.json')
    shutil.copy2(BUILD / 'test.json', dist / f'{name}.test-info.json')
    # Match upstream's directly downloadable gzip-compressed Linux executable.
    compressed = dist / f'workerd-linux-{asset_arch}.gz'
    with binary.open('rb') as source, compressed.open('wb') as target:
        with gzip.GzipFile(filename='workerd', mode='wb', fileobj=target, mtime=0) as archive:
            shutil.copyfileobj(source, archive)
    artifacts = [dist / f'{name}{suffix}' for suffix in ['.tar.gz', '.build-info.json', '.test-info.json']]
    artifacts.append(compressed)
    (dist / f'{name}.sha256').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in artifacts))
    print('Release assets:', dist)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['next-version', 'prepare', 'build', 'test', 'package', 'release'])
    parser.add_argument('--binary', help='Existing binary for test only; never relabelled as a release build.')
    args = parser.parse_args()
    if args.binary and args.command != 'test':
        parser.error('--binary is only supported for test')
    if args.command == 'release':
        build()
        test()
        package()
    elif args.command == 'test':
        test(args.binary)
    else:
        globals()[args.command.replace('-', '_')]()


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
