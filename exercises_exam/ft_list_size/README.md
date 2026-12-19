# ft_list_size

Fichiers à rendre : `ft_list_size.c`
Autorisé : aucune

Écrivez une fonction qui retourne le nombre d'éléments de la liste chaînée
passée en paramètre.

Prototype :

    int ft_list_size(t_list *begin_list);

Le fichier `ft_list.h` vous est fourni (il est déposé dans votre dossier de rendu).
Incluez-le (`#include "ft_list.h"`), vous n'avez pas à le rendre. Il contient :

    typedef struct    s_list
    {
        struct s_list *next;
        void          *data;
    }                 t_list;
