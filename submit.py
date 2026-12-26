###!/usr/bin/python

import io
import optparse
from collections import Counter
import re
import production_monitor as monitor
import configparser
import os
import sys
import shutil
import subprocess
import platform
import tarfile
import tempfile
import warnings
import getpass
import shlex
from pathlib import Path
from string import Template

import yaml

REPO = Path(__file__).resolve().parent


def parse_yaml(filename):
    with open(filename) as stream:
        cfg = yaml.safe_load(stream)
    common = cfg["Common"]
    if not common.get("production_area"):
        return cfg
    user = getpass.getuser()
    base = f"/eos/user/{user[0]}/{user}/cms-production"
    paths = {
        "USER": user,
        "INFP_OUTPUT": os.environ.get("INFP_OUTPUT", f"{base}/inputs"),
        "FP_OUTPUT": os.environ.get("FP_OUTPUT", f"{base}/ntuples"),
        "LHE_BASE": os.environ.get("LHE_BASE", common.get("lhe_base")),
        "BACKGROUND_BASE": os.environ.get("BACKGROUND_BASE", common.get("background_base")),
    }
    if "output_dir_base" in common:
        common["output_dir_base"] = Template(common["output_dir_base"]).substitute(paths)
    for name in common["tasks"]:
        task = cfg[name]
        if "input_directory" in task:
            task["input_directory"] = Template(task["input_directory"]).substitute(paths)
        if "input_files" in task:
            task["input_files"] = [Template(f).substitute(paths) for f in task["input_files"]]
    return cfg


def configure_production(cfg):
    """Resolve the shared build only when creating jobs, never on worker nodes."""
    marker = REPO / ".cmssw-build"
    selected = os.environ.get("CMSSW_BUILD") or (marker.read_text().strip() if marker.is_file() else None)
    common = cfg["Common"]
    kind = common["production_area"]
    release = "CMSSW_15_1_0_pre4"
    override = os.environ.get({"inputs": "INFP_AREA", "ntuple": "FP_AREA"}[kind])
    common["development_area"] = bool(override or not selected)
    if override:
        area = Path(override).expanduser().resolve()
    elif selected:
        build = Path(selected).resolve()
        if not any((build / name).is_file() for name in (".production-el8-ready", ".m20-el8-ready")):
            raise SystemExit(f"Incomplete EL8 build: {build}")
        area = {"inputs": build, "ntuple": build / "fp"}[kind] / release
    elif (os.environ.get("CMSSW_VERSION") == "CMSSW_14_0_9"
          and os.environ.get("CMSSW_BASE")
          and Path(os.environ["CMSSW_BASE"]).resolve() == REPO.parent.parent):
        area = {"inputs": Path.home(), "ntuple": Path.home() / "EleMu"}[kind] / release
    else:
        raise SystemExit("Run bash setup.sh or select an existing CMSSW area before --create")
    if area.name != release or not (area / "lib/el8_amd64_gcc12/.edmplugincache").is_file():
        raise SystemExit(f"Missing compiled EL8 runtime in {area}")
    print(f"Using {kind} runtime: {area}")
    common["runtime_path"] = area
    for step in cfg["Configuration"]:
        path = REPO / Template(step["cmssw_config"]).substitute(AREA=str(area))
        if not path.is_file():
            raise SystemExit(f"Missing configuration: {path}")
        step["cmssw_config"] = str(path)


def check_el8_sandbox(path):
    """Check the versioned glibc dependencies of the actual worker libraries."""
    incompatible = []
    with tarfile.open(path, "r|gz") as archive, tempfile.TemporaryDirectory() as scratch:
        library = Path(scratch) / "library.so"
        for member in archive:
            if not (member.isfile() and member.name.startswith("lib/") and
                    re.search(r"\.so(?:\.\d+)*$", member.name)):
                continue
            with archive.extractfile(member) as source, library.open("wb") as target:
                shutil.copyfileobj(source, target)
            result = subprocess.run(["readelf", "--wide", "--version-info", str(library)],
                                    capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"))
            if result.returncode:
                raise SystemExit(f"Cannot inspect {member.name}: {result.stderr.strip()}")
            versions = re.findall(r"Name: GLIBC_(\d+)\.(\d+)", result.stdout)
            required = max(((int(a), int(b)) for a, b in versions), default=(0, 0))
            if required > (2, 28):
                incompatible.append(f"{Path(member.name).name} (GLIBC_{required[0]}.{required[1]})")
    if incompatible:
        raise SystemExit("Incompatible with EL8 workers (glibc 2.28): " +
                         ", ".join(incompatible) +
                         ". Rebuild in cmssw-el8 and run --create again before submitting.")


def production_sandbox(area, destination, development=False):
    """Only replace the current sandbox after the candidate passes validation."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with tarfile.open(temporary, "w:gz", compresslevel=2) as archive:
            if development:
                add_development_runtime(archive, area)
            else:
                for name in ("python", "cfipython", "lib", "src"):
                    archive.add(area / name, arcname=name,
                                filter=lambda entry: None if "__pycache__" in entry.name.split("/") else entry)
        check_el8_sandbox(temporary)
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def add_development_runtime(archive, area):
    # Development areas can contain other projects, outputs and private files.
    arch = "el8_amd64_gcc12"
    packages = ("DataFormats/L1TCorrelator", "DataFormats/L1TParticleFlow",
                "L1Trigger/Phase2L1ParticleFlow", "L1Trigger/TrackTrigger",
                "SimTracker/TrackTriggerAssociation", "PhysicsTools/HepMCCandAlgos",
                "FastPUPPI/NtupleProducer")
    def add(path):
        if path.exists():
            archive.add(path, arcname=str(path.relative_to(area)),
                        filter=lambda entry: None if "__pycache__" in entry.name.split("/") else entry)

    for group in sorted({pkg.split("/")[0] for pkg in packages}):
        add(area / "python" / group / "__init__.py")
    for pkg in packages:
        add(area / "python" / pkg)
        add(area / "cfipython" / arch / pkg)
        # ROOT resolves custom methods such as PFTau::pfConstituents from these headers.
        if pkg.startswith("DataFormats/"):
            add(area / "src" / pkg / "interface")
        if pkg != "FastPUPPI/NtupleProducer":
            add(area / "src" / pkg / "python")
        add(area / "src" / pkg / "data")
    # The selected FastPUPPI script is transferred separately as input_cfg.
    lib = area / "lib" / arch
    prefixes = tuple(pkg.replace("/", "") for pkg in packages) + ("TrackTrigger",)
    plugins = set()
    for path in lib.iterdir():
        if path.name.startswith(tuple(p + prefix for p in ("", "lib", "plugin") for prefix in prefixes)):
            add(path)
            plugins.add(path.name)
    cache = lib / ".edmplugincache"
    data = b"".join(line for line in cache.read_bytes().splitlines(True)
                    if line.split() and line.split()[0].decode() in plugins)
    info = tarfile.TarInfo(str(cache.relative_to(area)))
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def required_branches(customizations):
    producers = {line.split("(", 1)[0].strip() for line in customizations}
    required = []
    enabled = True
    for line in (REPO / "tests/required_branches.txt").read_text().splitlines():
        line = line.strip()
        if line.startswith("# producer:"):
            enabled = line.split(":", 1)[1].strip() in producers
        elif enabled and line and not line.startswith("#"):
            required.append(line)
    return required


def production_files(task, proc):
    conf = Path(task.task_dir) / "conf"
    files = [Path(task.task_base_dir) / "sandbox.tgz", conf / "params.sh", conf / "validate_output.py"]
    if task.production_area == "ntuple":
        files.append(conf / "required_branches.txt")
    for index in range(len(task.cmssw_configs)):
        suffix = f"_step{index+1}" if len(task.cmssw_configs) > 1 else ""
        files += [conf / f"input{suffix}_cfg.py", conf / f"job_config{suffix}_{proc}.py"]
    return files


def production_job(mode, params, task):
    conf = Path(params["TEMPL_TASKCONFDIR"])
    params["TEMPL_TRANSFER"] = ",".join(map(str, production_files(task, "$(ProcId)")))
    with (conf / "params.sh").open("w") as stream:
        for key, value in (("MODE", mode), ("OUTFILE", task.output_file_name), ("OUTDIR", task.output_dir)):
            print(f"{key}={shlex.quote(str(value))}", file=stream)
    if task.production_area == "ntuple":
        required = required_branches(task.inline_customize)
        (conf / "required_branches.txt").write_text("\n".join(required))
    shutil.copy(REPO / "tests/validate_output.py", conf / "validate_output.py")
    shutil.copy(REPO / "templates/run_PRODUCTION.sh", conf / "run.sh")
    (conf / "run.sh").chmod(0o755)
    createCondorConfig("PRODUCTION", params)


class SandboxTarball(object):
    def __init__(self, name=None, mode='w:xz', params=None):
        self.params = params
        self.tarfile = tarfile.open(name=name, mode=mode, dereference=True)
        self.checksum = None
        self.content = None

    def addFiles(self, cfgOutputName=None):
        """
        Add the necessary files to the tarball
        """
        directories = ['python', 'cfipython', 'lib', 'biglib', 'module', 'bin']
        # Note that dataDirs are only looked-for and added under the src/ folder.
        # /data/ subdirs contain data files needed by the code
        # /interface/ subdirs contain C++ header files needed e.g. by ROOT6
        dataDirs = ['data', 'interface', 'python']

        # Tar up whole directories
        for directory in directories:
            fullPath = os.path.join(self.params['TEMPL_CMSSWBASE'], directory)
            print(("Checking directory %s" % fullPath))
            if os.path.exists(fullPath):
                print(("Adding directory %s to tarball" % fullPath))
                self.checkdirectory(fullPath)
                self.tarfile.add(fullPath, directory, recursive=True)

        # Search for and tar up "data" directories in src/
        srcPath = os.path.join(self.params['TEMPL_CMSSWBASE'], 'src')
        for root, _, _ in os.walk(srcPath):
            if os.path.basename(root) in dataDirs:
                directory = root.replace(srcPath, 'src')
                print(("Adding data directory %s to tarball" % root))
                self.checkdirectory(root)
                self.tarfile.add(root, directory, recursive=True)


    def writeContent(self):
        """Save the content of the tarball"""
        self.content = [(int(x.size), x.name) for x in self.tarfile.getmembers()]


    def close(self):
        """
        Calculate the checkum and close
        """
        self.writeContent()
        return self.tarfile.close()

    def printSortedContent(self):
        """
	To be used for diagnostic printouts
        returns a string containing tarball content as a list of files sorted by size
        already formatted for use in a print statement
        """
        sortedContent = sorted(self.content, reverse=True)
        biggestFileSize = sortedContent[0][0]
        ndigits = int(math.ceil(math.log(biggestFileSize+1, 10)))
        contentList = "\nsandbox content sorted by size[Bytes]:"
        for (size, name) in sortedContent:
            contentList += ("\n%" + str(ndigits) + "s\t%s") % (size, name)
        return contentList


    def checkdirectory(self, dir_):
        #checking for infinite symbolic link loop
        try:
            for root, _, files in os.walk(dir_, followlinks=True):
                for file_ in files:
                    os.stat(os.path.join(root, file_))
        except OSError as msg:
            err = '%sError%s: Infinite directory loop found in: %s \nStderr: %s' % \
                    (colors.RED, colors.NORMAL, dir_, msg)
            raise EnvironmentException(err)




class TaskConfig:
    def __init__(self, taskName, cfgfile):
        # print('Task: {}'.format(taskName))
        common_config = cfgfile['Common']
        task_config = cfgfile[taskName]

        self.production_area = common_config.get('production_area')
        self.task_name = taskName
        self.version = common_config['version']
        self.cmssw_configs = cfgfile['Configuration']
        

        for key, value in list(task_config.items()):
            setattr(self, key, value)

        self.task_base_dir = '{}/{}/'.format(
            common_config['name'],
            common_config['version'])
        self.task_dir = '{}/{}/{}'.format(
            common_config['name'],
            common_config['version'],
            taskName)
        if 'output_dir_base' in common_config.keys():
            self.output_dir_base = common_config['output_dir_base']
            self.output_dir = '{}/{}/{}/{}'.format(
                common_config['output_dir_base'],
                self.task_name,
                common_config['mode'],
                self.version)
        else:
            self.output_dir_base = None
            self.output_dir = '{}/{}/{}/{}'.format(
                'userOutput',
                self.task_base_dir,
                common_config['mode'],
                self.version)
        self.ncpu = common_config['ncpu']
        if 'max_memory' in common_config.keys():
            self.max_memory = common_config['max_memory']
        else:
            self.max_memory = 3000
        self.output_file_name = common_config['output_file_name']
        if 'storage_site' in common_config.keys():
            self.storage_site = common_config['storage_site']
        else:
            self.storage_site = 'T2_CH_CERN'

    def __str__(self):
        return 'task-name {}: version {}'.format(self.task_name, self.version)


def check_substitution_complete(template):
    if('TEMPL_' in template):
        for line in template.split('\n'):
            if 'TEMPL_' in line:
                raise RuntimeError(
                    'Templated argument below not addressed!\n{0}'.format(line))

def getLSs(file_name):
    from subprocess import Popen, PIPE
    lumis = []
    p = Popen('edmFileUtil --eventsInLumis {}'.format(file_name),
              stdout=PIPE,
              shell=True)
    pipe = p.stdout.read()
    lines = pipe.split('\n')
    for line in lines[4:-2]:
        lumis.append(line.split()[1])
    return lumis


def splitFiles(files, splitting_mode, splitting_granularity, max_events=None):
    split_files = []
    split_logic = []
    if splitting_mode == 'file_based':
        size = int(splitting_granularity)
        split_files = [files[i:i+size] for i in range(0, len(files), size)]
    elif splitting_mode == 'lumi_based':
        for file_name in files:
            # print file_name
            file_lss = getLSs(file_name)
            for ls in file_lss:
                split_files.append([file_name])
                logic = '1:{}-1:{}'.format(ls, ls)
                split_logic.append(logic)
    elif splitting_mode == 'event_ranges':
        njobs = int(max_events/splitting_granularity)
        for ij in range(0, njobs):
            split_files.append(files)
            split_logic.append(ij*int(splitting_granularity))
    
    # elif splitting_mode == 'EventAwareLumiBased' or splitting_mode == 'Automatic':
    #     pass
    else:
        print('[submission] Splitting-Mode: {} is not implemented! Exiting...'.format(splitting_mode))
        sys.exit(6)
    return split_files, split_logic


def getFilesForDataset(dataset, site=None):
    import time
    from subprocess import Popen, PIPE
    options = ''
    eC = 5
    count = 0
    site_query = ''
    if site is not None:
        site_query = ' and site={}'.format(site)
    query = 'dasgoclient {} --query "file dataset={} {}"'.format(options, dataset, site_query)

    # print query
    while (eC != 0 and count < 3):
        if count != 0:
            print('Sleeping, then retrying DAS')
            time.sleep(100)
        p = Popen(query,
                  stdout=PIPE,
                  universal_newlines=True,
                  shell=True)
        pipe = p.stdout.read()
        tupleP = os.waitpid(p.pid, 0)
        eC = tupleP[1]
        count = count+1
        if eC == 0:
            print("DAS succeeded after", count, "attempts", eC)
            return [filename for filename in pipe.split('\n') if '.root' in filename]
        else:
            print("DAS failed 3 times- I give up")
            return []



def getJobParams(mode, task_conf):
    params = {}
    # if mode in ['NTP', 'L1IN', 'SIMDIGI', 'INFP', 'FP', 'GENSIM']:
    if True:
        input_files = []
        if not task_conf.crab:
            if hasattr(task_conf, 'input_directory'):
                print(('Reading input files from directory: {}'.format(task_conf.input_directory)))
                directory = os.path.abspath(task_conf.input_directory)
                prefix = "file:"
                if directory.startswith("/eos/cms/"):
                    prefix = "root://eoscms.cern.ch/"
                elif directory.startswith(("/eos/user/", "/eos/home-")):
                    prefix = "root://eosuser.cern.ch/"
                input_files = [prefix + os.path.join(directory, name)
                               for name in sorted(os.listdir(directory)) if name.endswith(".root")]
            elif hasattr(task_conf, 'input_dataset'):
                print(('Reading input files from dataset: {}'.format(task_conf.input_dataset)))
                input_files = getFilesForDataset(task_conf.input_dataset, site='T2_CH_CERN')
            elif hasattr(task_conf, 'input_files'):
                print(('Reading input files : {}'.format(task_conf.input_files)))
                input_files = task_conf.input_files
            else:
                print(('ERROR: no input specified for task: {}'.format(task_conf.task_name)))
                sys.exit(1)
        # print input_files

        max_events = -1
        # NOTE: this is not considered when submitting tasks without crab...unless the splitting is event_ranges
        if(hasattr(task_conf, 'max_events')):
            max_events = task_conf.max_events

        if not task_conf.crab:
            split_files, split_logic = splitFiles(
                input_files, 
                task_conf.splitting_mode, 
                task_conf.splitting_granularity, 
                max_events)
            n_jobs_max = len(split_files)
            n_jobs = n_jobs_max
            if(hasattr(task_conf, 'max_njobs')):
                n_jobs = min(n_jobs_max, task_conf.max_njobs)

            print('preparing batch submission:')
            print('  # of files: {}'.format(len(input_files)))
            print('  # of jobs: {}'.format(n_jobs))
            if not n_jobs:
                raise SystemExit(f'No jobs for {task_conf.task_name}. Check inputs and splitting.')
            params['NJOBS'] = n_jobs
            params['TEMPL_JOBFLAVOR'] = task_conf.job_flavor
            params['INFILES'] = split_files
            params['SEEDS'] = list(range(1, n_jobs+1))
            params['SPLIT'] = split_logic
            if task_conf.splitting_mode == 'event_ranges':
                params['TEMPL_NEVENTS'] = task_conf.splitting_granularity
            else:
                params['TEMPL_NEVENTS'] = -1

        else:
            print('preparing crab submission')
            params['TEMPL_NEVENTS'] = max_events

        split_pu_files = []
        if(hasattr(task_conf, 'pu_dataset')):
            pu_files = getFilesForDataset(dataset=task_conf.pu_dataset, site=None)
            pu_splitting_granularity = min(100,  int(len(pu_files)/n_jobs))
            print("# of PU files: {}".format(len(pu_files)))
            print("# PU file per job: {}".format(pu_splitting_granularity))
            split_pu_files, split_pu_logic = splitFiles(files=pu_files,
                                                        splitting_mode='file_based',
                                                        splitting_granularity=pu_splitting_granularity)
            print(len(split_pu_files))
        # the first 2 are compulsory for all modes
        params['PUFILES'] = split_pu_files
        
        params['TEMPL_TASKBASEDIR'] = task_conf.task_base_dir
        params['TEMPL_ABSTASKBASEDIR'] = os.path.join(os.environ["PWD"], task_conf.task_base_dir)
        params['TEMPL_TASKDIR'] = task_conf.task_dir
        params['TEMPL_TASKCONFDIR'] = '{}/conf'.format(task_conf.task_dir)
        params['TEMPL_ABSTASKCONFDIR'] = os.path.join(os.environ["PWD"], params['TEMPL_TASKCONFDIR'])
        params['TEMPL_ABSTASKLOGDIR'] = os.path.join(os.environ["PWD"], params['TEMPL_TASKDIR'], 'logs')
        params['TEMPL_OUTFILE'] = task_conf.output_file_name
        params['TEMPL_OUTDIR'] = task_conf.output_dir
        params['TEMPL_NCPU'] = task_conf.ncpu

        params['TEMPL_MEMORY'] = task_conf.max_memory
        params['TEMPL_SPLITGRANULARITY'] = task_conf.splitting_granularity
        params['TEMPL_SPLITTINGMODE'] = task_conf.splitting_mode
        params['TEMPL_REQUESTNAME'] = task_conf.task_name
        if hasattr(task_conf, 'input_dataset'):
            params['TEMPL_INPUTDATASET'] = task_conf.input_dataset
        params['TEMPL_DATASETTAG'] = '{}_{}'.format(task_conf.task_name, task_conf.version)
        if task_conf.crab and task_conf.output_dir_base is not None:
            if task_conf.output_dir_base.startswith('/eos/cms'):
                params['TEMPL_CRABOUTDIR'] = task_conf.output_dir_base.split('/eos/cms')[1].replace('/cmst3/', '/group/cmst3/')
            else:
                warnings.warn('For crab submissions, setting the "output_dir_base" defines LFNDirBase which might be wrong!'
                              ' Make sure that the LFNDirBase looks reasonable. Default implementation for "/eos/cms"'
                              ' is defined.')
                params['TEMPL_CRABOUTDIR'] = task_conf.output_dir_base
        if hasattr(task_conf, 'inline_customize'):
            params['TEMPL_CUSTOMIZE'] = '\n'.join(task_conf.inline_customize)
        if hasattr(task_conf, 'storage_site'):
            params['TEMPL_STORAGE'] = task_conf.storage_site

        def get_from_env(variable):
            if variable in os.environ:
                return os.environ[variable]
            else:
                print(("ERROR: {} not found in shell enviroment!".format(variable)))
                sys.exit(11)

        if not task_conf.crab and not task_conf.production_area:
            if mode == '4STEPS':
                params['TEMPL_INFPAREA'] = get_from_env('INFP_AREA')
            params['TEMPL_SCRAMARCH'] = get_from_env('SCRAM_ARCH')
            params['TEMPL_CMSSWBASE'] = get_from_env('CMSSW_BASE')
            params['TEMPL_CMSSWVERSION'] = get_from_env('CMSSW_VERSION')


    else:
        print('Mode: {} is not implemented! Exiting...'.format(mode))
        sys.exit(4)
    return params


def formatFileList(input_files):
    input_file_names = ['\'{}\''.format(file_name) for file_name in input_files]
    return ',\n'.join(input_file_names)


def createJobSandbox(params):
    sb_tar_name = os.path.join(params['TEMPL_TASKBASEDIR'], 'sandbox.tgz')
    if not os.path.isfile(sb_tar_name):
        print(('--- Creating sandbox tar: {}'.format(sb_tar_name)))
        sb_tar = SandboxTarball(name=sb_tar_name, params=params)
        sb_tar.addFiles()
        sb_tar.close()
    else:
        print(('NOTE: Sandbox tar: {} already exists, reusing it!'.format(sb_tar_name)))

def createJobConfig(mode, params, step_name=None, in_file=None, out_file=None):
    step_name_str = ''
    if step_name:
        step_name_str = f'_{step_name}'
    custom_template_filename = 'templates/jobCustomization_{}_cfg.py'.format(mode)
    default_template_filename = 'templates/jobCustomization_{}_cfg.py'.format('DEFAULT')
    if not os.path.isfile(custom_template_filename):
        custom_template_filename = default_template_filename
    for job_idx in range(0, params['NJOBS']):
        custom_template_file = open(custom_template_filename)
        custom_template = custom_template_file.read()
        custom_template_file.close()
        # root cfg
        
        custom_template = custom_template.replace('TEMPL_ROOTCFG', f'input{step_name_str}_cfg')
        # input files
        file_list = formatFileList(params['INFILES'][job_idx])
        # we override the input file list for steps which are not the first one
        if in_file:
            file_list = formatFileList([in_file])
        custom_template = custom_template.replace('TEMPL_INFILES', file_list)
        if out_file:
            custom_template = custom_template.replace('TEMPL_OUTFILE', out_file)

        # pu files
        if len(params['PUFILES']) != 0:
            pu_file_list = formatFileList(params['PUFILES'][job_idx])
            custom_template = custom_template.replace('TEMPL_PUFILELIST', pu_file_list)

        if params['TEMPL_SPLITTINGMODE'] == 'lumi_based':
            if len(params['SPLIT']) != 0:
                job_logic = params['SPLIT'][job_idx]
                custom_template += 'process.source.lumisToProcess = cms.untracked.VLuminosityBlockRange("{}")\n'.format(job_logic)
        elif params['TEMPL_SPLITTINGMODE'] == 'event_ranges':
            #params['TEMPL_FIRSTLUMI'] = 1000+job_idx
            params['TEMPL_FIRSTLUMI'] = 0
            params['TEMPL_SKIPENVETS'] = params['SPLIT'][job_idx]


        custom_template = custom_template.replace('TEMPL_SEED', str(params['SEEDS'][job_idx]*100))

        templs_keys = [key for key in list(params.keys()) if 'TEMPL_' in key]
        for key in templs_keys:
            custom_template = custom_template.replace(key, str(params[key]))

        # we now check that all templated arguments have been addressed
        if('TEMPL_') in custom_template:
            print("*** ERROR: not all the templated arguments of file {} have been addressed!".format(custom_template_filename))
            for line in custom_template.split('\n'):
                if 'TEMPL_' in line:
                    print(line)
            sys.exit(20)

        job_config_file = open(os.path.join(params['TEMPL_TASKCONFDIR'], f'job_config{step_name_str}_{job_idx}.py'), 'w')
        job_config_file.write(custom_template)
        job_config_file.close()


def createCondorConfig(mode, params):
    condor_template_name = 'templates/condorSubmit_{}.sub'.format(mode)
    default_template_name = 'templates/condorSubmit_{}.sub'.format('DEFAULT')
    if not os.path.isfile(condor_template_name):
        condor_template_name = default_template_name
    condor_template_file = open(condor_template_name)
    condor_template = condor_template_file.read()
    condor_template_file.close()
    condor_template = condor_template.replace('TEMPL_NJOBS', str(params['NJOBS']))
    templs_keys = [key for key in list(params.keys()) if 'TEMPL_' in key]
    for key in templs_keys:
        condor_template = condor_template.replace(key, str(params[key]))

    check_substitution_complete(condor_template)
    condor_file = open(os.path.join(params['TEMPL_TASKCONFDIR'], 'condorSubmit.sub'), 'w')
    condor_file.write(condor_template)
    condor_file.close()


def createJobExecutable(mode, params):
    run_template_name = 'templates/run_{}.sh'.format(mode)
    default_template_name = 'templates/run_{}.sh'.format('DEFAULT')
    if not os.path.isfile(run_template_name):
        run_template_name = default_template_name
    shutil.copy(run_template_name, '{}/run.sh'.format(params['TEMPL_TASKCONFDIR']))
    shutil.copy('templates/copy_files.sh', '{}/copy_files.sh'.format(params['TEMPL_TASKDIR']))
    os.chmod(os.path.join(params['TEMPL_TASKDIR'], 'copy_files.sh'),  0o754)
    shutil.copy('templates/cmssw_setup.sh', '{}/cmssw_setup.sh'.format(params['TEMPL_TASKBASEDIR']))
    os.chmod(os.path.join(params['TEMPL_TASKBASEDIR'], 'cmssw_setup.sh'),  0o754)
    params_file = open(os.path.join(params['TEMPL_TASKCONFDIR'], 'params.sh'), 'w')
    templs_keys = [key for key in list(params.keys()) if 'TEMPL_' in key]
    for key in templs_keys:
        # print(key)
        # print(str(params[key]))
        # print(str(params[key]).encode("unicode_escape").decode())
        if(key != 'TEMPL_CUSTOMIZE'):
            params_file.write('{}={}\n'.format(key.split('_')[1], str(params[key]).encode("unicode_escape").decode()))
    
    params_file.close()


def createCrabConfig(mode, params):
    crab_template_name = 'templates/crab_{}.py'.format(mode)
    default_template_name = 'templates/crab_{}.py'.format('DEFAULT')
    if not os.path.isfile(crab_template_name):
        crab_template_name = default_template_name
    crab_template_file = open(crab_template_name)
    crab_template = crab_template_file.read()
    crab_template_file.close()
    templs_keys = [key for key in list(params.keys()) if 'TEMPL_' in key]
    for key in templs_keys:
        crab_template = crab_template.replace(key, str(params[key]))

    if 'TEMPL_CRABOUTDIR' not in templs_keys:
        crab_template_lines = crab_template.split('\n')
        crab_template_lines = [line for line in crab_template_lines if 'outLFNDirBase' not in line]
        crab_template = '\n'.join(crab_template_lines)

    check_substitution_complete(crab_template)
    crab_file = open(os.path.join(params['TEMPL_TASKCONFDIR'], 'crab.py'), 'w')
    crab_file.write(crab_template)
    crab_file.close()


def createTaskSetup(task_config, config_file):
    mode = config_file['Common']['mode']
    pwd = os.environ["PWD"]
    if not os.path.exists(task_config.task_dir):
        print("   creating task directory {}".format(task_config.task_dir))
        os.makedirs(task_config.task_dir)
        os.mkdir(task_config.task_dir+'/conf/')
        os.mkdir(task_config.task_dir+'/logs/')

    if not os.path.exists(task_config.output_dir):
        try:
            os.makedirs(task_config.output_dir)
        except:
            print('   ERROR: output dir {} doesn\'t exist: please create it first!'.format(task_config.output_dir))
            print("Unexpected error:", sys.exc_info()[0])
            print(sys.exit(2))

    # shutil.copy(task_config.cmssw_config, '{}/conf/input_cfg.py'.format(task_config.task_dir))
    

    params = getJobParams(mode, task_config)
    if not task_config.crab:
        # pickler(task_config.cmssw_config, 'input_cfg.py')
        # shutil.move("input_cfg.py", '{}/conf/input_cfg.py'.format(task_config.task_dir))
        # shutil.move("input_cfg.pkl", '{}/conf/input_cfg.pkl'.format(task_config.task_dir))
        previous_step_out_file = None
        out_file = None
        for ic,config in enumerate(task_config.cmssw_configs):
            lastc = (ic == len(task_config.cmssw_configs) - 1)
            step_name = None
            step_name_str_ = ''

            if len(task_config.cmssw_configs) > 1:
                step_name = f'step{ic+1}'
                step_name_str_ = f'_{step_name}'
            
            if not lastc:
                out_file = f'out{step_name_str_}.root'
            else:
                out_file = None

            shutil.copy(config['cmssw_config'], f'{task_config.task_dir}/conf/input{step_name_str_}_cfg.py')
            createJobConfig(config['mode'], params, step_name, previous_step_out_file, out_file)
            previous_step_out_file = f'file:{out_file}'

        if task_config.production_area:
            production_job(mode, params, task_config)
            if monitor.SITE.is_file():
                monitor.snapshot(task_config, config_file)
        else:
            createJobSandbox(params)
            createCondorConfig(mode, params)
            createJobExecutable(mode, params)
    else:
        # FIXME: should throw an error if more than 1 step used with crab
        shutil.copy(task_config.cmssw_configs[0]['cmssw_config'], '{}/conf/input_cfg.py'.format(task_config.task_dir))
        createCrabConfig(mode, params)
    return


def submitTask(sub_name, task_config, dry_run=False):
    conf = Path(task_config.task_dir) / "conf"
    if task_config.crab:
        command = ["crab", "submit", str(conf / "crab.py")]
    else:
        batch = f"{task_config.task_name}_{sub_name}_{task_config.version}"
        command = ["condor_submit", "-batch-name", batch]
        if dry_run:
            command += ["-dry-run", str(conf / "condor.ads")]
        command.append(str(conf / "condorSubmit.sub"))
    if task_config.crab or dry_run or not task_config.production_area or not monitor.SITE.is_file():
        subprocess.run(command, check=True)
        return
    if not (conf / "monitor.json").is_file():
        raise SystemExit("Run --create to snapshot the settings before submitting this task")
    command.insert(1, "-terse")
    try:
        result = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True)
    except subprocess.CalledProcessError as exc:
        if exc.stdout:
            print(exc.stdout.strip(), file=sys.stderr)
        raise SystemExit(f"condor_submit failed (exit {exc.returncode}). Check the queue before retrying.") from None
    print(result.stdout.strip())
    try:
        cluster = int(re.search(r"(?m)^\s*(\d+)\.\d+", result.stdout)[1])
        monitor.register(task_config, cluster, batch)
        print(f"Recorded cluster {cluster} in the production monitor")
    except Exception as exc:
        print(f"Already submitted. Do not resubmit. Monitor error: {exc}", file=sys.stderr)


def getCondorCluster(task_config):
    # clusterId = 529700
    condorLogs = [x for x in os.listdir(os.path.join(task_config.task_dir, 'logs')) if x.endswith('.log')]
    if not condorLogs:
        raise SystemExit(f"No Condor logs for {task_config.task_name} yet")
    clusterId = max(int(name.split('.')[1]) for name in condorLogs)
    # print condorLogs
    return clusterId


def printStatus(task, cluster):
    """Report live queue data and the latest known state after queue removal."""
    subprocess.run(["condor_q", str(cluster)], check=True)
    folder = Path(task.task_dir)
    log = folder / "logs" / f"condor.{cluster}.log"
    states = monitor.event_states(log, cluster)
    if states:
        print(f"Cluster {cluster}:", ", ".join(
            f"{state} {n}" for state, n in Counter(states.values()).items()))
    else:
        print(f"Cluster {cluster}: waiting for the first event in {log}")


def printDoc(task_configs):
    import git
    cmssw_src = os.path.join(os.environ['CMSSW_BASE'], 'src')

    cmssw_repo = git.Repo(cmssw_src)
  
    

    print('\n\n\n')
    print(f'## {task_configs[0].version}')

    print(f'   * directory: `{os.environ["PWD"]}`')
    print(f'   * CMSSW version: `{os.environ["CMSSW_VERSION"]}`')
    print(f'   * CMSSW git branch: `{cmssw_repo.active_branch.name}`')


    for pkg in ['Phase2EGTriggerAnalysis', 'FastPUPPI']:
        ntp_src = os.path.join(cmssw_src, pkg)
        if(os.path.exists(ntp_src)):
            ntp_repo = git.Repo(ntp_src)
            print(f'   * `{pkg}` git branch: `{ntp_repo.active_branch.name}`')

    if len(task_configs[0].cmssw_configs) > 1:
        print(f'   * config files:')
        
        for ic,conf in enumerate(task_configs[0].cmssw_configs):
            print(f'       - step{ic}: `{conf["cmssw_config"]}`, mode: `{conf["mode"]}`')
    else:
        print(f'   * config file: `{task_configs[0].cmssw_configs[0]["cmssw_config"]}` mode: `{task_configs[0].cmssw_configs[0]["mode"]}`')


    print(f'   * tasks:')
    for task in task_configs:
        print(f'      * `{task.task_name}`')
        if hasattr(task, 'input_dataset'):
            print(f'          * dataset: `{task.input_dataset}`')
        if hasattr(task, 'input_directory'):
            print(f'          * dataset: `{task.input_directory}`')

import multiprocessing
import time
import glob

class TaskManager:
    def __init__(self, sub_name, tasks, num_processes, local_dir_base):
        self.tasks = tasks
        self.num_processes = num_processes
        self.sub_name = sub_name
        self.local_dir_base = local_dir_base

    def configure(self, task_config, cluster, job_id):
        # Simulate configuration step
        print(f"Configuring task {task_config}")
        job_dir = os.path.join(self.local_dir_base, f'{self.sub_name}_{task_config.version}_{task_config.task_name}_{cluster}_{job_id}')
        os.mkdir(job_dir)
        if task_config.production_area:
            for path in production_files(task_config, job_id):
                shutil.copy(path, job_dir)
            shutil.copy(Path(task_config.task_dir) / "conf/run.sh", job_dir)
            return job_dir
        shutil.copy(f'{task_config.task_base_dir}/sandbox.tgz' , job_dir)
        shutil.copy(f'{task_config.task_base_dir}/cmssw_setup.sh' , job_dir)
        shutil.copy(f'{task_config.task_dir}/copy_files.sh' , job_dir)
        shutil.copy(f'{task_config.task_dir}/conf/params.sh' , job_dir)
        shutil.copy(f'{task_config.task_dir}/conf/run.sh' , job_dir)
        shutil.copy(f'{task_config.task_dir}/conf/input_cfg.py' , job_dir)
        shutil.copy(f'{task_config.task_dir}/conf/job_config_{job_id}.py' , job_dir)
        return job_dir

    def execute(self, task):
        def execute_script_in_dir(directory, command, stdout_file, stderr_file):
            print(f'dir: {directory}')
            print(f'command: {command}')
            print(f'std out: {stdout_file}')
            print(f'std err: {stderr_file}')
            # Execute the script
            with open(stdout_file, "a") as stdout_f:
                with open(stderr_file, "a") as stderr_f:
                    # Execute the script in the subprocess
                    proc = subprocess.Popen(command, cwd=directory, stdout=stdout_f, stderr=stderr_f, env=None if task_config.production_area else {})
                    proc.wait()
            print(f'process return code: {proc.returncode}')
            return proc.returncode

        # execute_script_in_dir(job_dir, 'cmssw_setup.sh')
        print (task)
        task_config = task[0]
        cluster = task[1]
        job = task[2]
        # Simulate execution step
        print(f"Executing task {task_config}, cluster: {cluster}, job: {job}")
        job_dir = self.configure(task_config, cluster, job)
        stdout_file = f'{job_dir}/local_{cluster}_{job}.out'
        stderr_file = f'{job_dir}/local_{cluster}_{job}.err'
        command = ['bash', 'run.sh', str(cluster), str(job)]
        if task_config.production_area and subprocess.check_output(['rpm', '-E', '%{rhel}']).strip() != b'8':
            command = ['cmssw-el8', '--'] + command
        copyRet = execute_script_in_dir(job_dir, command, stdout_file, stderr_file)
        if copyRet == 0 and not task_config.production_area:
            copyRet = execute_script_in_dir(job_dir, ['./copy_files.sh'], stdout_file, stderr_file)
        shutil.copy(stdout_file , f'{task_config.task_dir}/logs/')
        shutil.copy(stderr_file , f'{task_config.task_dir}/logs/')
        if copyRet == 0:
            shutil.rmtree(job_dir)
        elif task_config.production_area:
            raise RuntimeError(f"Local job failed. See {stderr_file}")


    def count_exec_files(self, task_config):
        if task_config.production_area:
            submit = Path(task_config.task_dir) / "conf/condorSubmit.sub"
            return int(next(line.split()[1] for line in submit.read_text().splitlines() if line.startswith("queue ")))
        # Use glob to find files matching the pattern
        matching_files = glob.glob(f'{task_config.task_dir}/conf/job_config_*.py')
        return len(matching_files)

    def run(self):
        with multiprocessing.Pool(processes=self.num_processes) as pool:
            args_list = []
            for task in self.tasks:
                n_jobs = self.count_exec_files(task)
                # n_jobs = 2
                print(f"task: {task} # of jobs: {n_jobs}")
                for job in range(0, n_jobs):
                    args_list.append((task, 0, job))
                    # self.execute((task, 0, job))
            pool.map(self.execute, args_list)

def main():
    usage = ('usage: %prog [options]\n'
             + '%prog -h for help')
    parser = optparse.OptionParser(usage)
    parser.add_option('-f', '--file', dest='CONFIGFILE', help='specify the yaml configuration file')
    parser.add_option("--create", action="store_true", dest="CREATE", default=False, help="create the job configuration")
    parser.add_option("--dry-run", action="store_true", dest="DRY_RUN", help="validate created HTCondor jobs without submitting")
    parser.add_option("--submit", action="store_true", dest="SUBMIT", default=False, help="submit the jobs to condor")
    parser.add_option("--status", action="store_true", dest="STATUS", default=False, help="check the status of the condor tasks")
    parser.add_option("--run-local", action="store_true", dest="RUN", default=False, help="run the tasks on the local host")
    parser.add_option("--doc", action="store_true", dest="DOC", default=False, help="print setup for documentation")
    parser.add_option('-j', '--jobs', dest='NJOBS', help='specify the # of parallel jobs for local processing', default=4)
    parser.add_option('-d', '--dir', dest='LOCALDIR', help='specify the top local directory for local jobs')

    parser.add_option("--task", action="append", dest="TASKS", help="select one YAML task (repeatable)")
    global opt, args
    (opt, args) = parser.parse_args()

    cfgfile = parse_yaml(opt.CONFIGFILE)
    
    sub_name = cfgfile['Common']['name']
    tasks = cfgfile['Common']['tasks']
    if opt.TASKS:
        for name in opt.TASKS:
            if name not in tasks:
                parser.error(f"Unknown task: {name}")
        tasks = list(dict.fromkeys(opt.TASKS))
    if opt.CREATE and cfgfile["Common"].get("production_area"):
        configure_production(cfgfile)
    task_configs = []
    print(tasks)
    for task in tasks:
        task_configs.append(TaskConfig(task, cfgfile))

    for task_conf in task_configs:
        print(task_conf)

    if opt.CREATE:
        common = cfgfile["Common"]
        if common.get("production_area") and any(not task.crab for task in task_configs):
            base = Path(task_configs[0].task_base_dir)
            base.mkdir(parents=True, exist_ok=True)
            production_sandbox(common["runtime_path"], base / "sandbox.tgz", common["development_area"])
        for task_conf in task_configs:
            print('-- Creating task {}'.format(task_conf.task_name))
            # 1 create local dir
            createTaskSetup(task_conf, cfgfile)
    elif opt.DRY_RUN:
        if any(task.crab for task in task_configs):
            parser.error("--dry-run supports HTCondor tasks only")
        for task_conf in task_configs:
            submitTask(sub_name, task_conf, dry_run=True)
    elif opt.SUBMIT:
        for base in {task.task_base_dir for task in task_configs if task.production_area and not task.crab}:
            check_el8_sandbox(Path(base) / "sandbox.tgz")
        for task_conf in task_configs:
            print('-- Submitting task {}'.format(task_conf.task_name))
            # 1 create local dir
            submitTask(sub_name, task_conf)
    elif opt.RUN:
        if not opt.LOCALDIR:
            print("Error: LOCALDIR not specified. Please use the -d option to specify the top local directory for local jobs.")
            parser.print_help()
            exit(1)
        tm = TaskManager(sub_name, task_configs, int(opt.NJOBS), opt.LOCALDIR)
        tm.run()
    elif opt.STATUS:
        for task_conf in task_configs:
            print('-- Status of task {}'.format(task_conf.task_name))
            clusterId = getCondorCluster(task_conf)
            printStatus(task_conf, clusterId)
            print('   out dir: {}'.format(task_conf.output_dir))
    elif opt.DOC:
        printDoc(task_configs)

    if (opt.SUBMIT or opt.STATUS) and monitor.SITE.is_file() and any(
            task.production_area and not task.crab for task in task_configs):
        # Use the lxplus Python environment even when cmsenv is active.
        try:
            subprocess.run(["/usr/bin/python3", "-I", str(REPO / "production_monitor.py")],
                           check=True, env={k: v for k, v in os.environ.items()
                                            if k not in ("LD_LIBRARY_PATH", "LD_PRELOAD")})
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"Dashboard refresh failed: {exc}. Retry production_monitor.py only.", file=sys.stderr)

if __name__ == "__main__":
    main()
